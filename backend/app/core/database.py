"""SQLAlchemy engine, session factory and FastAPI dependency.

Sync SQLAlchemy 2.0 with psycopg 3. FastAPI runs sync endpoints in a thread
pool, so this is simple and fast enough for this workload; switching to
async later only touches this module and the repositories.
"""

from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def make_engine(url: str) -> Engine:
    return create_engine(
        url,
        pool_pre_ping=True,  # drop dead connections instead of erroring mid-request
        pool_size=5,
        max_overflow=8,  # Supabase allows 15 connections in all
        # Session timezone = UTC (offset 0) so timestamps round-trip as UTC whatever the
        # server's locale. "GMT" rather than "UTC": it is built into PostgreSQL, so it also
        # works on builds shipped without the IANA timezone files (e.g. portable binaries).
        connect_args={"connect_timeout": 5, "options": "-c timezone=GMT"},
    )


engine = make_engine(str(get_settings().database_url))
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """One session per request; rolled back automatically on error."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_session_factory() -> sessionmaker:
    """For work that opens its own sessions (the reply agent commits per email). Tests override it."""
    return SessionLocal


def check_database(db: Session) -> bool:
    """True if a trivial query succeeds."""
    db.execute(text("SELECT 1"))
    return True
