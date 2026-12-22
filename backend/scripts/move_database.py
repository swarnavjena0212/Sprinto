"""Copy everything from DATABASE_URL into an empty database, then prove both hold the same rows.

    PYTHONPATH=. python scripts/move_database.py            # into SUPABASE_DATABASE_URL (read from backend/.env)
    PYTHONPATH=. python scripts/move_database.py --rehearse # into TEST_DATABASE_URL, which is wiped first

The source is only read. The target must be empty. One transaction: a failure leaves no partial copy.
Stop the backend first, so nothing changes while it runs. Connection details are never printed.
"""

import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.core.database import make_engine

BACKEND = Path(__file__).resolve().parents[1]


def target_url(rehearse: bool) -> str:
    if rehearse:
        return str(get_settings().test_database_url)
    env = {**dotenv_values(BACKEND / ".env", interpolate=False), **os.environ}
    raw, password = env.get("SUPABASE_DATABASE_URL") or "", (env.get("SUPABASE_DB_PASSWORD") or "").strip()
    if not raw.strip():
        sys.exit("SUPABASE_DATABASE_URL is empty in backend/.env.")
    if not password:
        sys.exit("SUPABASE_DB_PASSWORD is empty in backend/.env.")
    try:
        url = make_url(raw.strip())
        port = url.port
    except Exception:
        sys.exit("SUPABASE_DATABASE_URL is not a valid address. It holds no password; that goes in SUPABASE_DB_PASSWORD.")
    if port == 6543:
        sys.exit("That is the Transaction pooler (port 6543). Copy the Session pooler address (port 5432).")
    url = url.set(drivername="postgresql+psycopg", password=password).update_query_dict({"sslmode": "require"})
    return url.render_as_string(hide_password=False)


def tables(conn) -> list[str]:
    return list(conn.scalars(text("select tablename from pg_tables where schemaname='public' order by 1")))


def fingerprint(conn, table: str) -> tuple[int, str]:
    return tuple(conn.execute(text(
        f"select count(*), md5(coalesce(string_agg(md5(j), '' order by md5(j) collate \"C\"), '')) "
        f"from (select to_jsonb(t)::text as j from public.\"{table}\" t) x")).one())


def main() -> None:
    rehearse = "--rehearse" in sys.argv
    src_url, dst_url = str(get_settings().database_url), target_url(rehearse)
    a, b = make_url(src_url), make_url(dst_url)
    if (a.host, a.port, a.database) == (b.host, b.port, b.database):
        sys.exit("Source and target are the same database.")
    source, target = make_engine(src_url), make_engine(dst_url)
    try:
        with target.connect() as c:
            print("Connected:", c.scalar(text("show server_version")))
    except Exception as exc:  # the message can contain the host and user: only the kind is shown
        low = str(exc).lower()
        sys.exit("Could not connect: " + ("the password was refused." if "password" in low or "auth" in low
                                          else "the server was not found or did not answer."))
    if rehearse:
        with target.begin() as c:
            c.execute(text("drop schema public cascade"))
            c.execute(text("create schema public"))

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.attributes["database_url"] = dst_url
    command.upgrade(cfg, "head")

    with source.connect().execution_options(isolation_level="REPEATABLE READ") as s, target.begin() as t:
        names = [n for n in tables(s) if n != "alembic_version"]
        versions = [c.scalar(text("select version_num from alembic_version")) for c in (s, t)]
        if versions[0] != versions[1]:
            sys.exit("The two databases are on different table versions. Nothing was copied.")
        if missing := set(names) - set(tables(t)):
            sys.exit(f"Tables missing in the target: {sorted(missing)}. Nothing was copied.")
        if full := [n for n in names if t.scalar(text(f'select exists(select 1 from public."{n}")'))]:
            sys.exit(f"The target already has rows in {full}. Nothing was copied.")

        links = t.execute(text("select conrelid::regclass::text, conname, pg_get_constraintdef(oid) from pg_constraint "
                               "where contype='f' and connamespace='public'::regnamespace")).all()
        for table, name, _ in links:
            t.execute(text(f'alter table {table} drop constraint "{name}"'))
        for n in names:
            t.execute(text(f'alter table public."{n}" disable trigger user'))
            cols = ", ".join(f'"{c}"' for c in s.scalars(text(
                "select column_name from information_schema.columns where table_schema='public' and table_name=:t "
                "and is_generated='NEVER' order by ordinal_position"), {"t": n}))
            with s.connection.cursor() as out, t.connection.cursor() as into:
                with out.copy(f'copy public."{n}" ({cols}) to stdout') as r, \
                        into.copy(f'copy public."{n}" ({cols}) from stdin') as w:
                    for chunk in r:
                        w.write(chunk)
            t.execute(text(f'alter table public."{n}" enable trigger user'))
        for table, name, definition in links:  # adding them back checks every row
            t.execute(text(f'alter table {table} add constraint "{name}" {definition}'))
        for n, col in t.execute(text("select table_name, column_name from information_schema.columns where "
                                     "table_schema='public' and (is_identity='YES' or column_default like 'nextval%')")).all():
            t.execute(text(f"select setval(pg_get_serial_sequence('public.\"{n}\"', '{col}'), "
                           f'coalesce(max("{col}"), 1), max("{col}") is not null) from public."{n}"'))
        for n in tables(t):  # closes Supabase's public web API; the app owns the tables and is not affected
            t.execute(text(f'alter table public."{n}" enable row level security'))

        rows, wrong = 0, []
        for n in names:
            left, right = fingerprint(s, n), fingerprint(t, n)
            rows += left[0]
            if left != right:
                wrong.append(n)
        if wrong:
            raise SystemExit(f"These tables do not match: {wrong}. The copy was undone.")
    print(f"Copied and checked: {len(names)} tables, {rows} rows, {len(links)} links. Both databases match.")


if __name__ == "__main__":
    main()
