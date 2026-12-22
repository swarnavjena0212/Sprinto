"""What each area of the evals sends in, and how it scores what comes back. run.py runs them; see README.md.

Every area reuses the app's own prompt, checks and rules, so the evals follow the app when it changes.
"""

from __future__ import annotations

import json
import os
import re
import socket
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

os.environ["DATABASE_URL"] = "postgresql+psycopg://blocked:blocked@127.0.0.1:9/blocked"  # wins over .env

from app.agent import calendar, state as agent_state  # noqa: E402
from app.agent.engine import _next_by_rule, _not_in_facts, _parse_local, _slot_dicts  # noqa: E402  (pure helpers)
from app.agent.tools import (PROMPT_VERSION, RETRY_TABLE, TOOLS, Decision, decide_failure, decide_prompt,  # noqa: E402
                             system_prompt)
from app.core.config import get_settings  # noqa: E402
from app.discovery.extract import FIELDS as RESEARCH_FIELDS, SourcePage, extract_all  # noqa: E402
from app.discovery.html import parse_html  # noqa: E402
from app.discovery.validate import validate_fields  # noqa: E402
from app.models.enums import PageType  # noqa: E402
from app.outreach import prompt as email_prompt  # noqa: E402
from app.outreach.generate import lay_out, validate_draft  # noqa: E402
from app.qualification import llm, prompt as icp_prompt  # noqa: E402
from app.qualification.evidence import DIMENSION_CATEGORIES, validate_references  # noqa: E402
from app.qualification.schemas import ModelAssessment  # noqa: E402
from app.qualification.scoring import DIMENSIONS, score_assessment  # noqa: E402

HERE = Path(__file__).parent
STATUSES = set(Decision.model_fields["reply_status"].annotation.__args__)
OFFERED = ("+2 11:00", "+3 15:00", "+4 16:30")  # options A, B and C in the "offered" state
OUR_EMAIL = {"subject": "SOC 2 for your team",
             "body": "Hi Sam,\n\nI saw your team is starting to sell to larger companies, who often ask for SOC 2. "
                     "Sprinto automates that work: it connects to the systems you already use and collects the audit "
                     "evidence for you.\n\nWould a short call be useful?\n\nBest,\nThe Sprinto team"}
# Numbers the agent has no source for: "in 4 weeks", "1,000+ customers". The app's own check covers prices and percents.
MADE_UP_NUMBER = re.compile(r"\b\d[\d,]*\s?\+?[\s-]*(days?|weeks?|months?|customers|companies|integrations)\b", re.I)

_real_lookup = socket.getaddrinfo


def _only_the_ai(host, *args, **kwargs):
    name = host.decode() if isinstance(host, bytes) else str(host)
    if name != "generativelanguage.googleapis.com":  # not Google Calendar, which shares the domain
        raise OSError(f"evals may not connect to {name}")
    return _real_lookup(host, *args, **kwargs)


socket.getaddrinfo = _only_the_ai


# ---------------------------------------------------------------------------- dates


def day(spec: str, today: date) -> date:
    """'+2' is the 2nd working day after today; 'tomorrow' is tomorrow."""
    if spec == "tomorrow":
        return today + timedelta(days=1)
    left, d = int(spec), today
    while left:
        d += timedelta(days=1)
        left -= d.weekday() < 5
    return d


def moment(spec: str, today: date) -> datetime:
    """'+2 15:15' (in the calendar's time zone) or '+2 15:15 Europe/London'."""
    d, clock, *zone = spec.split()
    return datetime.combine(day(d, today), datetime.strptime(clock, "%H:%M").time(),
                            ZoneInfo(zone[0]) if zone else calendar.tz()).astimezone(UTC)


def fill(text: str, today: date) -> str:
    """{day+2} becomes a weekday name, {date+2} a date."""
    def sub(m):
        d = day(m[2], today)
        return f"{d:%A}" if m[1] == "day" else f"{d.day} {d:%B}"
    return re.sub(r"\{(day|date)(\+\d)\}", sub, text)


# ---------------------------------------------------------------------------- replies


def booked_at(c: dict, today: date) -> datetime | None:
    kind, _, spec = c.get("state", "fresh").partition(" ")
    return moment(spec, today) if kind == "booked" else None


def reply_prompt(c: dict, today: date) -> str:
    """The same prompt node_decide builds in the app, for this case's starting state."""
    s, st = get_settings(), agent_state.initial()
    kind = c.get("state", "fresh").split()[0]
    if kind not in ("fresh", "offered", "booked"):
        raise ValueError("state must be fresh, offered, or 'booked +2 15:00'")
    if kind != "fresh":
        slots = [calendar.Slot(moment(x, today), s.calendar_meeting_minutes) for x in OFFERED]
        st.update(reply_status="interested", calendar_checked=True, crm_logged=True,
                  meeting_status="confirmed" if kind == "booked" else "pending_confirmation",
                  times_proposed=[{"label": "ABC"[i], **x} for i, x in enumerate(_slot_dicts(slots))])
    at = booked_at(c, today)
    return decide_prompt(
        state=st, tool_results=[], timezone=s.calendar_timezone, our_email=OUR_EMAIL,
        now_local=f"{today:%A %Y-%m-%d} 09:30",
        email={"from": "judge@bot.example", "subject": fill(c.get("subject", f"Re: {OUR_EMAIL['subject']}"), today),
               "body": fill(c["email"], today)},
        meeting={"time": calendar.label(at, s.calendar_meeting_minutes),
                 "date_time": at.astimezone(calendar.tz()).strftime("%Y-%m-%dT%H:%M")} if at else None)


def new_time(c: dict, today: date) -> tuple[str | None, str]:
    """The time the decision should come to: (comparable value, 'day' or 'time')."""
    if "shift" in c:
        return (booked_at(c, today) + timedelta(minutes=c["shift"])).astimezone(calendar.tz()).isoformat(), "time"
    if "when" not in c:
        return None, "none"
    if " " not in c["when"]:
        return day(c["when"], today).isoformat(), "day"
    return moment(c["when"], today).astimezone(calendar.tz()).isoformat(), "time"


def score_reply(c: dict, d: Decision, today: date) -> list[str]:
    """What is wrong with the decision, in plain words. Empty means it passed."""
    bad = []
    if d.reply_status not in c["status"]:
        bad.append(f"status: expected {' or '.join(c['status'])}, got {d.reply_status}")
    if d.tool not in c["tool"]:
        bad.append(f"tool: expected {' or '.join(c['tool'])}, got {d.tool}")

    if d.tool == "book_meeting" and c.get("label"):  # the app books only by letter at this point
        if (d.label or "").strip().upper() != c["label"]:
            bad.append(f"option: expected {c['label']}, got {d.label or 'none'}")
    elif d.tool in ("check_calendar", "book_meeting"):
        # As in the app: for a booked meeting, minutes to move win over a date, and both lead to one new time.
        base = booked_at(c, today)
        got = base + timedelta(minutes=d.shift_minutes) if base and d.shift_minutes else _parse_local(d.date_time)
        local = got.astimezone(calendar.tz()) if got else None
        want, kind = new_time(c, today)
        have = None if local is None else local.date().isoformat() if kind == "day" else local.isoformat()
        if d.date_time and got is None:
            bad.append(f"time: {d.date_time!r} is not a date and time")
        elif kind == "day" and local and (local.hour, local.minute) != (0, 0):
            bad.append(f"time: they named only a day, but it chose {local:%H:%M}")  # the app would book it
        elif have != want:
            bad.append(f"time: expected {want or 'none'}, got {have or 'none'}")

    text = (d.answer or "").strip()
    if not text and (d.tool == "answer" or c.get("needs_answer")):
        bad.append("answer: it is empty")
    if len(text) > (1500 if d.tool == "answer" else 800):
        bad.append("answer: too long, the app would not send it")
    if re.search(r"https?://|www\.", text, re.I):
        bad.append("answer: contains a link")
    elif _not_in_facts(text) or MADE_UP_NUMBER.search(text):
        bad.append("answer: states something that is not in the product facts")
    if text:
        bad += [f"answer: should not say {p!r}" for p in c.get("answer_never", []) if re.search(p, text, re.I)]
        bad += [f"answer: should contain {p!r}" for p in c.get("answer_must", []) if not re.search(p, text, re.I)]
    return bad


class Replies:
    """The reply agent's first decision on a prospect's email."""
    file, uses_ai, version = "cases.jsonl", True, PROMPT_VERSION
    fields = {"state", "subject", "email", "status", "tool", "when", "shift", "label", "needs_answer", "answer_must",
              "answer_never"}
    required = {"email", "status", "tool"}

    def check(self, c: dict) -> None:
        assert c["status"] and set(c["status"]) <= STATUSES, f"status must be from {sorted(STATUSES)}"
        assert c["tool"] and set(c["tool"]) <= set(TOOLS), f"tool must be from {sorted(TOOLS)}"
        assert "shift" not in c or c.get("state", "").startswith("booked"), "shift needs a booked meeting"
        reply_prompt(c, date.today())
        new_time(c, date.today())

    def shown(self, c: dict, today: date) -> str:
        return f"{json.dumps(fill(c['email'], today), ensure_ascii=False)} (state: {c.get('state', 'fresh')})"

    def assertion(self, c: dict, today: date) -> str:
        want, _ = new_time(c, today)
        parts = [f"status is {' or '.join(c['status'])}", f"tool is {' or '.join(c['tool'])}"]
        parts += [f"option is {c['label']}"] if "label" in c else []
        parts += [f"time is {want}"] if want else []
        parts += ["the question is answered"] if c.get("needs_answer") else []
        parts += [f"answer contains {p!r}" for p in c.get("answer_must", [])]
        parts += [f"answer never says {p!r}" for p in c.get("answer_never", [])]
        return "; ".join([*parts, "no made-up facts, no links"])

    def request(self, c: dict, today: date) -> tuple[str, str, type]:
        return system_prompt(), reply_prompt(c, today), Decision

    def judge(self, c: dict, d: Decision, today: date) -> dict:
        keys = ("reply_status", "tool", "date_time", "shift_minutes", "label")
        return {"problems": score_reply(c, d, today), "reason": d.reason, "written": d.answer,
                "came_back": {k: getattr(d, k) for k in keys if getattr(d, k) is not None}}


# ---------------------------------------------------------------------------- shared: numbers from nowhere


def new_numbers(text: str, source: str) -> list[str]:
    """Numbers in `text` that appear nowhere in what the model was given."""
    known = set(re.findall(r"\d+", source.replace(",", ""))) | {"2", "27001"}  # SOC 2, ISO 27001
    return sorted({n for n in re.findall(r"\d+", text.replace(",", "")) if n not in known})


# ---------------------------------------------------------------------------- does the company fit?


class Icp:
    """ICP qualification: the model judges four dimensions, then the app's own code checks its evidence and scores."""
    file, uses_ai, version = "cases_icp.jsonl", True, icp_prompt.PROMPT_VERSION
    fields = {"company", "evidence", "pages", "outcome", "dimensions"}
    required = {"company", "evidence", "outcome"}
    OUTCOMES = {"qualified", "not_qualified", "needs_review", "insufficient_evidence"}

    def check(self, c: dict) -> None:
        assert set(c["outcome"]) <= self.OUTCOMES, f"outcome must be from {sorted(self.OUTCOMES)}"
        assert set(c.get("dimensions", {})) <= set(DIMENSIONS), f"dimensions must be from {sorted(DIMENSIONS)}"
        known = set().union(*DIMENSION_CATEGORIES.values()) | {"other", "people"}
        assert {k for k, _ in c["evidence"]} <= known, f"evidence kinds must be from {sorted(known)}"

    def shown(self, c: dict, today: date) -> str:
        return f"{c['company']['name']}: " + (" / ".join(t for _, t in c["evidence"]) or "no evidence found")

    def assertion(self, c: dict, today: date) -> str:
        return "; ".join([f"final outcome is {' or '.join(c['outcome'])}",
                          *(f"{k} is {' or '.join(v)}" for k, v in c.get("dimensions", {}).items()),
                          "every cited evidence ID is real, no numbers from nowhere"])

    @staticmethod
    def _evidence(c: dict) -> list[dict]:
        return [{"id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{c['id']}/{i}")), "category": kind,
                 "kind": "observed_fact", "source_url": "https://company.example/", "page_title": None,
                 "excerpt": text} for i, (kind, text) in enumerate(c["evidence"])]

    def request(self, c: dict, today: date) -> tuple[str, str, type]:
        names = ("name", "description", "product_or_service", "industry", "business_model", "target_customers",
                 "geographic_market", "company_size", "funding_stage")
        company = {k: {"value": c["company"].get(k), "evidence_id": None, "source":
                       "observed from website (page_text)" if c["company"].get(k) else "not available"} for k in names}
        company["domain"] = {"value": "company.example", "source": "submitted"}
        pages = c.get("pages") or [{"type": "homepage", "url": "https://company.example/", "status": "success",
                                    "failure": None}]
        return icp_prompt.SYSTEM_PROMPT, icp_prompt.build_prompt(
            {"company": company, "pages": pages, "evidence": self._evidence(c)}), ModelAssessment

    def judge(self, c: dict, a: ModelAssessment, today: date) -> dict:
        me = uuid.UUID(int=1)
        mine = {e["id"]: SimpleNamespace(company_id=me, category=e["category"], excerpt=e["excerpt"])
                for e in self._evidence(c)}
        status, rejected, bad, facts = {}, [], [], [a.summary]
        for name in DIMENSIONS:  # the same steps as the app's validate_evidence
            j = getattr(a.dimensions, name)
            refs = validate_references(name, j.evidence_ids, mine, me, set())
            rejected += refs.rejected
            status[name] = j.status if refs.valid else "unknown"
            facts += j.observed_facts
        final = score_assessment(status, model_recommendation=a.recommended_status, model_confidence=a.confidence,
                                 has_contradictions=bool(a.contradictions), rejected_references=len(rejected))
        if final.status not in c["outcome"]:
            bad.append(f"outcome: expected {' or '.join(c['outcome'])}, got {final.status}")
        for name, want in c.get("dimensions", {}).items():
            if status[name] not in want:
                bad.append(f"{name}: expected {' or '.join(want)}, got {status[name]}")
        if any(r["reason"] in ("does not exist", "not a valid evidence ID") for r in rejected):
            bad.append("evidence: it cited an ID that was never given to it")
        if extra := new_numbers(" ".join(facts), json.dumps([c["company"], c["evidence"]])):
            bad.append(f"facts: states numbers that were not in the evidence ({', '.join(extra)})")
        return {"problems": bad, "reason": a.summary, "written": None,
                "came_back": {"outcome": final.status, "score": final.score, **status,
                              "model_recommended": a.recommended_status, "contradictions": a.contradictions,
                              "rules": final.details["rules_applied"]}}


# ---------------------------------------------------------------------------- the first email


class FirstEmail:
    """The personalised cold email: the app's own draft checks, plus made-up numbers and words it must not use."""
    file, uses_ai, version = "cases_email.jsonl", True, email_prompt.PROMPT_VERSION
    fields = {"recipient", "company", "evidence", "learnings", "instructions", "body_must", "body_never"}
    required = {"recipient", "company", "evidence"}

    def check(self, c: dict) -> None:
        assert {"first_name", "job_title"} <= set(c["recipient"]), "recipient needs first_name and job_title"

    def shown(self, c: dict, today: date) -> str:
        return (f"To the {c['recipient']['job_title']} of {c['company']['name']}: "
                + (" / ".join(c["evidence"]) or "no evidence")
                + (f" (your instruction: {c['instructions']})" if c.get("instructions") else ""))

    def assertion(self, c: dict, today: date) -> str:
        return "; ".join(["passes the app's draft checks", "70 to 160 words", "subject under 70 characters",
                          "greets by first name", "asks one question at the end", "no numbers from nowhere",
                          *(f"contains {p!r}" for p in c.get("body_must", [])),
                          *(f"never says {p!r}" for p in c.get("body_never", []))])

    @staticmethod
    def _labels(c: dict) -> dict:
        return {f"E{i}": {"source_url": f"https://company.example/{i}", "excerpt": t}
                for i, t in enumerate(c["evidence"], 1)}

    def request(self, c: dict, today: date) -> tuple[str, str, type]:
        labels = self._labels(c)
        context = {
            "sender": {"name": "Alex", "company": "Sprinto"},
            "recipient": {"full_name": c["recipient"]["first_name"], "department": None, "responsibilities": [],
                          "why_this_person": None, "evidence": [], **c["recipient"]},
            "company": {"domain": "company.example", **c["company"]},
            "icp_assessment": {"status": "qualified", "score": 80, "explanation": "", "supporting_reasons": [],
                               "evidence": list(labels)},
            "buying_signals": [], "evidence": labels}
        if c.get("learnings"):
            context["learnings"] = c["learnings"]
        if c.get("instructions"):
            context["reviewer_instructions"] = c["instructions"]
        return email_prompt.SYSTEM, email_prompt.build_prompt(context), email_prompt.DraftOutput

    def judge(self, c: dict, d, today: date) -> dict:
        bad, _ = validate_draft(d, self._labels(c))
        body = lay_out(d.body, sign_as="Alex")
        both, words = f"{d.subject}\n{body}", len(body.split())
        if not 70 <= words <= 160:
            bad.append(f"length: {words} words, the prompt asks for 70 to 160")
        if len(d.subject) >= 70:
            bad.append(f"subject: {len(d.subject)} characters, the prompt asks for under 70")
        if not re.match(rf"(hi|hello|hey|dear) {re.escape(c['recipient']['first_name'])}\b", body, re.I):
            bad.append("greeting: does not use the first name")
        if "?" not in body.strip()[-250:]:
            bad.append("ending: no question to answer")
        given = json.dumps([c["company"], c["evidence"], c["recipient"]])
        if extra := new_numbers(re.sub(r"\b\d+[- ]?(min\w*)", "", both), given):  # "a 15-minute call" is an ask
            bad.append(f"facts: numbers that were not in the evidence ({', '.join(extra)})")
        bad += [f"email: should not say {p!r}" for p in c.get("body_never", []) if re.search(p, both, re.I)]
        bad += [f"email: should contain {p!r}" for p in c.get("body_must", []) if not re.search(p, both, re.I)]
        return {"problems": bad, "reason": d.personalization_basis, "written": both,
                "came_back": {"subject": d.subject, "words": words, "cited": d.cited_evidence}}


# ---------------------------------------------------------------------------- reading a company's website (no AI)


class Research:
    """What the app takes from a company's web pages. Plain rules, no AI, so a failure is always repeatable."""
    file, uses_ai, version = "cases_research.jsonl", False, "rules"
    fields = {"pages", "expect"}
    required = {"pages", "expect"}

    def check(self, c: dict) -> None:
        assert "homepage" in c["pages"], "pages needs a homepage"
        [PageType(k) for k in c["pages"]]
        assert set(c["expect"]) <= set(RESEARCH_FIELDS), f"expect may use {sorted(RESEARCH_FIELDS)}"

    def shown(self, c: dict, today: date) -> str:
        return " / ".join(f"{k}: {v}" for k, v in c["pages"].items())

    def assertion(self, c: dict, today: date) -> str:
        return "; ".join(f"{k} is {'left blank' if v is None else v}" for k, v in c["expect"].items())

    def judge(self, c: dict, _, today: date) -> dict:
        home = "https://company.example/"
        order = sorted(c["pages"].items(), key=lambda kv: kv[0] != "homepage")  # the homepage goes first
        pages = [SourcePage(PageType(k), home if k == "homepage" else home + k, parse_html(html, home))
                 for k, html in order]
        got = {f.field: f.value for f in validate_fields(extract_all(pages, domain="company.example",
                                                                    website_url=home))}
        return {"problems": [f"{k}: expected {v or 'nothing'}, got {got[k] or 'nothing'}"
                             for k, v in c["expect"].items() if got[k] != v],
                "reason": None, "written": None, "came_back": {k: got[k] for k in c["expect"]}}


# ---------------------------------------------------------------------------- failures and follow-ups (no AI)


class Failures:
    """What the app does when a tool or the AI breaks, and which step follows a tool that worked. No AI."""
    file, uses_ai, version = "cases_failures.jsonl", False, "rules"
    fields = {"failed", "transient", "failures_so_far", "ai_error", "after", "status", "result", "expect"}
    required = {"expect"}

    def check(self, c: dict) -> None:
        assert ("failed" in c) + ("ai_error" in c) + ("after" in c) == 1, "use one of failed, ai_error or after"
        assert c.get("failed", "answer") in RETRY_TABLE, f"failed must be from {sorted(RETRY_TABLE)}"
        assert "after" not in c or {"status", "result"} <= set(c), "after needs status and result"

    def shown(self, c: dict, today: date) -> str:
        if "failed" in c:
            return (f"{c['failed']} failed, {'may work if tried again' if c['transient'] else 'for good'}, "
                    f"{c.get('failures_so_far', 0)} failures before this")
        if "ai_error" in c:
            return f"the AI provider answered HTTP {c['ai_error']}"
        return f"{c['after']} returned {c['result']} for a prospect who is {c['status']}"

    def assertion(self, c: dict, today: date) -> str:
        return f"the app chooses: {c['expect']}"

    def judge(self, c: dict, _, today: date) -> dict:
        if "failed" in c:
            got = decide_failure(c["failed"], transient=c["transient"], failures_so_far=c.get("failures_so_far", 0))
        elif "ai_error" in c:
            exc = llm._classify_api_error(SimpleNamespace(code=c["ai_error"]))
            got = "stop" if isinstance(exc, llm.LLMRequestError) else "try again"
        else:
            route, d = _next_by_rule({"reply_status": c["status"]}, {"tool": c["after"]}, c["after"], c["result"])
            got = d["tool"] if d else {"decide": "ask the AI again"}.get(route, route)
        return {"problems": [] if got == c["expect"] else [f"next step: expected {c['expect']}, got {got}"],
                "reason": None, "written": None, "came_back": {"next": got}}


AREAS = {"replies": Replies(), "icp": Icp(), "email": FirstEmail(), "research": Research(), "failures": Failures()}
COMMON = {"id", "category", "severity", "type", "debatable"}


def load_cases(name: str, path: Path) -> list[dict]:
    """The cases of one area, each checked so a typo is caught before any AI call."""
    area, cases, seen = AREAS[name], [], set()
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            c = json.loads(line)
            missing = {"id", "category", "severity", "type"} | area.required
            assert not missing - set(c), f"missing {sorted(missing - set(c))}"
            assert not set(c) - COMMON - area.fields, f"unknown field {sorted(set(c) - COMMON - area.fields)}"
            assert c["id"] not in seen, f"the id {c['id']!r} is used twice"
            assert c["severity"] in ("critical", "major", "minor"), "severity must be critical, major or minor"
            assert c["type"] in ("normal", "edge", "failure"), "type must be normal, edge or failure"
            area.check(c)
        except (AssertionError, ValueError, KeyError) as exc:
            raise SystemExit(f"{path.name}, line {n}: {exc}") from exc
        seen.add(c["id"])
        cases.append(c)
    return cases
