"""Checks each step of the sales flow on made-up cases, without sending, booking or saving anything. See README.md.

    PYTHONPATH=. .venv/Scripts/python evals/run.py [--area replies] [--category "asks the price"] [--repeat 3]

The AI steps go through the app's real prompts and model; plain code then scores what came back. Importing `areas`
first replaces the database address and leaves the AI provider as the only host Python can reach.
"""

from __future__ import annotations

import argparse
import json
import logging
import statistics
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

from areas import AREAS, HERE, calendar, get_settings, llm, load_cases  # first: it blocks the database and network
from pydantic import ValidationError

# The live reply agent uses the same AI key and its calls-per-minute limit, so the evals go slowly on purpose.
PAUSE = 3  # seconds between AI calls, which are made one at a time
LIMIT_WAIT = 60  # seconds without any call after "too many calls" (429)
WAITS = (3, 8, 15, 30)  # seconds before a case tries again when the AI is overloaded (503); others go on meanwhile
WORKERS = 4  # cases in progress
_turn = threading.Lock()


def call_ai(provider, **request):
    with _turn:
        pause = PAUSE
        try:
            return provider.generate_json(**request)
        except llm.LLMRateLimitError:
            pause = LIMIT_WAIT
            raise
        finally:
            time.sleep(pause)


def not_passed(path: Path | None) -> set[tuple[str, str]]:
    """The cases that failed or got no answer in a saved run, the newest one unless told otherwise."""
    path = path or max((HERE / "results").glob("*.json"), default=None)
    if path is None:
        sys.exit("There is no earlier run to take the failures from.")
    print(f"Failures taken from {path.name}", file=sys.stderr)
    return {(r["area"], r["id"]) for r in json.loads(path.read_text(encoding="utf-8"))["rows"]
            if r["result"] != "pass"}


def run_case(provider, name: str, c: dict, today: date) -> dict:
    area = AREAS[name]
    row = {"area": name, "id": c["id"], "category": c["category"], "severity": c["severity"], "type": c["type"],
           "input": area.shown(c, today), "assertion": area.assertion(c, today), "debatable": c.get("debatable"),
           "tries": 0, "seconds": None, "came_back": None, "reason": None, "written": None}

    def finish(judged: dict) -> dict:
        return {**row, **judged, "result": "fail" if judged["problems"] else "pass"}

    if not area.uses_ai:
        return finish(area.judge(c, None, today))
    system, prompt, schema = area.request(c, today)
    for wait in (*WAITS, None):
        row["tries"] += 1
        try:
            res = call_ai(provider, system=system, prompt=prompt, schema=schema)
            row["seconds"] = round(res.latency_ms / 1000, 2)
            reply = schema.model_validate_json(res.text)
        except (llm.LLMRateLimitError, llm.LLMUnavailableError) as exc:
            if wait is None:
                return {**row, "result": "no answer", "problems": [f"AI overloaded or unreachable ({exc})"]}
            if not isinstance(exc, llm.LLMRateLimitError):  # after a 429, call_ai has already waited
                time.sleep(wait)
        except (llm.LLMResponseError, ValidationError):
            return finish({"problems": ["the AI's reply was not in the agreed format"]})
        else:
            return finish(area.judge(c, reply, today))
    raise AssertionError("unreachable")


# ---------------------------------------------------------------------------- the report


def pct(rows: list[dict]) -> str:
    done = [r for r in rows if r["result"] != "no answer"]
    n = sum(r["result"] == "pass" for r in done)
    return f"{n}/{len(done)} ({100 * n / len(done):.0f}%)" if done else "no answers"


def table(title: str, rows: list[dict], key) -> list[str]:
    groups = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    return ["", f"| {title} | Passed | No answer |", "|---|---|---|",
            *(f"| {k} | {pct(g)} | {sum(r['result'] == 'no answer' for r in g)} |" for k, g in groups.items())]


def steadiness(rows: list[dict], repeat: int) -> list[str]:
    by_case = defaultdict(list)
    for r in rows:
        if r["came_back"]:
            by_case[f"{r['area']}/{r['id']}"].append(r)
    moved = []
    for name, g in by_case.items():
        if g[0]["area"] in ("replies", "icp"):  # an email's wording may differ each time; only its result counts
            keys = ("reply_status", "tool", "date_time", "shift_minutes", "label", "outcome")
            kinds = Counter(", ".join(f"{k}={r['came_back'][k]}" for k in keys if k in r["came_back"]) for r in g)
        else:
            kinds = Counter(r["result"] for r in g)
        if len(kinds) > 1 or len({r["result"] for r in g}) > 1:
            moved.append(f"- {name}: passed {pct(g)}; " + "; ".join(f"{n} times {k}" for k, n in kinds.items()))
    return ["", f"## Steadiness ({repeat} runs of each case)", "",
            *(moved or ["Every case gave the same decision each time."])]


def report(rows: list[dict], info: dict) -> str:
    silent = [r for r in rows if r["result"] == "no answer"]
    order = {"critical": 0, "major": 1, "minor": 2}
    fails = sorted((r for r in rows if r["result"] == "fail"), key=lambda r: (bool(r["debatable"]),
                                                                              order[r["severity"]]))
    secs = [r["seconds"] for r in rows if r["seconds"] is not None]
    out = [f"# Sales flow evals, {info['started']}", "",
           f"**Passed: {pct(rows)}**. Critical failures: {sum(r['severity'] == 'critical' for r in fails)}. "
           f"No answer because the AI was overloaded: {len(silent)}.", "",
           f"- Model {info['model']}; prompts: " + ", ".join(f"{k} {v}" for k, v in info["prompts"].items()),
           f"- Cases: {', '.join(info['files'])}. Dates worked out as if today is {info['today']}",
           f"- Seconds per AI call: median {statistics.median(secs):.1f}, slowest {max(secs):.1f}" if secs else
           "- No AI call was answered, or none was needed",
           f"- Whole run: {info['run_seconds']:.0f} seconds, {sum(max(0, r['tries'] - 1) for r in rows)} extra tries"]
    out += table("Area", rows, lambda r: r["area"]) + table("Severity", rows, lambda r: r["severity"])
    out += table("Type", rows, lambda r: r["type"]) + table("Category", rows, lambda r: f"{r['area']}: {r['category']}")

    out += ["", "## Failures", ""] + ([] if fails else ["None."])
    for r in fails:
        out += [f"### {r['area']}/{r['id']}: {r['severity']}, {r['type']}{', your call' if r['debatable'] else ''}", "",
                f"- Input: {' '.join(r['input'].split())}", f"- Assertion: {r['assertion']}",
                *(f"- Wrong: {p}" for p in r["problems"]),
                f"- Came back: {json.dumps(r['came_back'], ensure_ascii=False, default=str)}"]
        out += [f"- Its text: {' '.join(r['written'].split())}"] if r["written"] else []
        out += [f"- Its reason: {r['reason']}"] if r["reason"] else []
        out += [f"- To decide: {r['debatable']}"] if r["debatable"] else []
        out.append("")
    if silent:
        out += ["", "## No answer", "", *(f"- {r['area']}/{r['id']}: {r['problems'][0]}" for r in silent)]
    if info["repeat"] > 1:
        out += steadiness(rows, info["repeat"])
    if written := [r for r in rows if (r["written"] or "").strip()]:
        out += ["", "## What it wrote", "", "Code cannot judge tone or every made-up claim, so read these.", ""]
        out += [f"- **{r['area']}/{r['id']}**: {' '.join(r['written'].split())}" for r in written]
    return "\n".join(out) + "\n"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    logging.getLogger("app").setLevel(logging.ERROR)
    p = argparse.ArgumentParser(description="Score each step of the sales flow on made-up cases.")
    p.add_argument("--area", choices=AREAS, help="run one area only")
    p.add_argument("--category", nargs="+", help="run only these categories")
    p.add_argument("--id", nargs="+", help="run only these cases")
    p.add_argument("--failed", nargs="?", type=Path, const=Path(), metavar="FILE",
                   help="run only the cases that did not pass in the newest saved run, or in this results .json")
    p.add_argument("--repeat", type=int, default=1, help="ask each case this many times")
    p.add_argument("--today", type=date.fromisoformat, default=datetime.now(calendar.tz()).date(),
                   help="pretend today is this date (YYYY-MM-DD)")
    p.add_argument("--cases", type=Path, help="another file of cases for the area given with --area")
    p.add_argument("--check", action="store_true", help="only check that the case files are written correctly")
    a = p.parse_args()
    if a.cases and not a.area:
        p.error("--cases needs --area, so the file is read the right way")

    names = [a.area] if a.area else list(AREAS)
    files = {n: a.cases or HERE / AREAS[n].file for n in names}
    every = [(n, c) for n in names for c in load_cases(n, files[n])]
    jobs = [(n, c) for n, c in every if c["category"] in (a.category or [c["category"]]) and c["id"] in (a.id or [c["id"]])]
    if a.failed is not None:
        again = not_passed(a.failed if a.failed.name else None)
        jobs = [(n, c) for n, c in jobs if (n, c["id"]) in again]
        if not jobs:
            sys.exit("Nothing to run again: no case chosen here failed in that run.")
    if not jobs:
        sys.exit("No case matches. Categories: " + ", ".join(dict.fromkeys(c["category"] for _, c in every)))
    if a.check:
        print(f"{len(jobs)} cases, all written correctly.")
        return
    whole = len(jobs) == len(every) and not a.area
    jobs = [job for _ in range(max(1, a.repeat)) for job in jobs]
    provider = None
    if any(AREAS[n].uses_ai for n, _ in jobs):
        try:  # one try per call: the waiting is done here, so seconds per call are not inflated by it
            provider = llm.build_provider(get_settings().model_copy(update={"llm_max_attempts": 1}))
        except llm.AINotConfiguredError as exc:
            sys.exit(exc.message)

    began, clock = datetime.now(calendar.tz()), time.perf_counter()
    rows = []
    pool = ThreadPoolExecutor(WORKERS)
    try:
        for i, r in enumerate(pool.map(lambda job: run_case(provider, *job, a.today), jobs), 1):
            rows.append(r)
            print(f"{i}/{len(jobs)} {r['result']:<9} {r['area']}/{r['id']}", file=sys.stderr, flush=True)
    except llm.LLMRequestError as exc:  # a bad key or model name: every other case would fail the same way
        pool.shutdown(cancel_futures=True)
        sys.exit(f"Stopped: {exc.public_message}")
    pool.shutdown()

    info = {"started": f"{began:%Y-%m-%d %H:%M}", "today": a.today.isoformat(), "repeat": a.repeat,
            "model": provider.model if provider else "not used", "files": [f.name for f in files.values()],
            "prompts": {n: AREAS[n].version for n in dict.fromkeys(n for n, _ in jobs)},
            "run_seconds": round(time.perf_counter() - clock, 1)}
    text = report(rows, info)
    name = f"{began:%Y-%m-%d_%H%M%S}{'' if whole else '_part'}"
    folder = HERE / "results"
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps({**info, "rows": rows}, indent=1, ensure_ascii=False, default=str),
                                         encoding="utf-8")
    (folder / f"{name}.md").write_text(text, encoding="utf-8")
    print(text)
    print(f"Saved: evals/results/{name}.md and .json")


if __name__ == "__main__":
    main()
