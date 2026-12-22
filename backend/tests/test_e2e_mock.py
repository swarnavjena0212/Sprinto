"""Mock end-to-end run of the reply agent, written up as a readable transcript.

Everything around the agent is dummy: companies, prospects and their replies, the mail sender, the inbox and
Google Calendar — nothing is sent or booked, and it runs on the test database. The one real part is Gemini, which reads
each reply and decides the next step, because that is the part worth testing. Skipped unless asked for:

    E2E_MOCK=1 pytest tests/test_e2e_mock.py -s -p no:warnings

With E2E_FAKE_AI=1 a rule-based stand-in reads the replies instead of Gemini (for when Gemini is down): it
sees exactly the JSON Gemini would and must pass the same code gate, so only the reading is simplified.

The transcript is written to docs/E2E_MOCK_RUN.md.
"""

from __future__ import annotations

import itertools
import json
import os
import re
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.agent import calendar, engine as agent, google_calendar
from app.agent.inbox import InboundEmail
from app.core.config import BACKEND_DIR, Settings, get_settings
from app.models import Company, Meeting, OutreachThread, ThreadEvent
from app.qualification.llm import LLMResult, build_provider
from tests.test_outreach import FakeSender, _wire, approve, new_draft, send, use_sender  # noqa: F401

pytestmark = pytest.mark.skipif(os.environ.get("E2E_MOCK") != "1", reason="mock run; set E2E_MOCK=1")
DOMAIN = "in.sprinto.example"
REPORT = BACKEND_DIR.parent / "docs" / "E2E_MOCK_RUN.md"
_ids = itertools.count(1)
_sections: list[str] = []
_brain: list[str] = []


# ---------------------------------------------------------------------------- dummy world


class DummyInbox:
    def __init__(self):
        self.emails: list[InboundEmail] = []

    def reply(self, t: OutreachThread, body: str, at: datetime):
        self.emails.append(InboundEmail(id=f"in-{next(_ids)}", sender=t.prospect_email,
                                        to=(f"r-{t.reply_token}@{DOMAIN}",), subject=f"Re: {t.subject}",
                                        received_at=at, message_id=f"<reply-{next(_ids)}@prospect.example>",
                                        body=body))

    def recent(self):
        return list(self.emails)

    def fetch(self, e):
        return e


class DummyGoogle:
    """An empty Google Calendar that remembers the agent's own events."""

    def __init__(self):
        self.events: dict[str, tuple[datetime, datetime]] = {}
        self.moves = 0

    def busy(self, start, end):
        return [(a, b) for a, b in self.events.values() if a < end and start < b]

    def book(self, *, event_id, start, minutes, moving=None, **_):
        end = start + timedelta(minutes=minutes)
        if google_calendar.without(self.busy(start, end), moving):
            raise google_calendar.SlotTaken("Something else is on the calendar at that time.", transient=False)
        self.moves += event_id in self.events
        self.events[event_id] = (start, end)
        return google_calendar.Booking(event_id, "https://meet.google.com/demo-abcd-efg")


class StandInBrain:
    """Reads the reply with plain rules and asks for one tool at a time, like the model would."""

    name, model = "stand-in", "rule-based stand-in (Gemini was unavailable)"
    _MONTHS = "january february march april may june july august september october november december".split()
    _DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()

    def generate_json(self, *, system, prompt, schema):
        p = json.loads(prompt)
        out = self.decide(p)
        out.setdefault("quote", "")
        return LLMResult(text=json.dumps(out), provider=self.name, model=self.model, latency_ms=1, attempts=1,
                         usage={})

    def _when(self, body: str, now: datetime) -> str | None:
        """A time the prospect named: '22 December at 11:00', or 'Friday ... 3pm'."""
        m = re.search(r"(\d{1,2}) (" + "|".join(self._MONTHS) + r") at (\d{1,2}):(\d{2})", body)
        if m:
            d = datetime(now.year, self._MONTHS.index(m[2]) + 1, int(m[1]), int(m[3]), int(m[4]))
            return d.replace(year=d.year + (d < now.replace(tzinfo=None))).strftime("%Y-%m-%dT%H:%M")
        day = next((i for i, n in enumerate(self._DAYS) if n in body), None)
        hm = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)", body)
        if day is None or not hm:
            return None
        hour = int(hm[1]) % 12 + (12 if hm[3] == "pm" else 0)
        ahead = (day - now.weekday()) % 7 or 7
        d = (now + timedelta(days=ahead)).replace(hour=hour, minute=int(hm[2] or 0))
        return d.strftime("%Y-%m-%dT%H:%M")

    def decide(self, p: dict) -> dict:
        st, email, results = p["state"], p.get("prospect_email") or {}, p["tool_results"]
        body = (email.get("body") or "").lower()
        now = datetime.strptime(p["now"].split(" ", 1)[1], "%Y-%m-%d %H:%M")
        last = results[-1] if results else None
        # what the reply means
        if "out of the office" in body or "out of office" in body:
            return {"reply_status": "unclear", "tool": "hand_off", "reason": "Out-of-office auto-reply."}
        if any(k in body for k in ("take me off", "not interested", "no thanks", "went with", "happy with")):
            status = "not_interested"
        else:
            when = self._when(body, now)
            moving = bool(p.get("booked_meeting")) and any(k in body for k in ("move", "push", "instead"))
            countering = bool(st["times_proposed"]) and ("none of those" in body or "instead" in body)
            status = "counter_proposed" if countering else "interested"
        if status == "not_interested":
            if not results:
                return {"reply_status": status, "tool": "update_crm", "note": "Declined by email.",
                        "reason": "They say no and ask to be removed."}
            return {"reply_status": status, "tool": "done", "reason": "Outcome logged."}
        pick = re.search(r"\b(?:option\s+)?([abc])\b (?:works|is perfect)", body) or (
            re.search(r"the (first) one", body))
        label = {"first": "A"}.get(pick[1], pick[1].upper()) if pick else None
        # which tool next
        if last is None:
            if label and not moving:
                return {"reply_status": status, "tool": "book_meeting", "label": label,
                        "reason": f"They picked option {label}."}
            if when:
                return {"reply_status": status, "tool": "check_calendar", "date_time": when,
                        "reason": "They asked for a specific time."}
            return {"reply_status": status, "tool": "check_calendar", "reason": "Interested: find free times."}
        res = last.get("result") or {}
        if last["tool"] == "check_calendar":
            if res.get("status") == "free" and when:
                return {"reply_status": status, "tool": "book_meeting", "date_time": when,
                        "reason": "That time is free."}
            return {"reply_status": status, "tool": "propose_time", "reason": "Offer the free times found."}
        if last["tool"] == "book_meeting" and res.get("status") == "busy":
            return {"reply_status": status, "tool": "check_calendar", "reason": "Taken: find other times."}
        if last["tool"] == "book_meeting" and res.get("status") == "booked":
            return {"reply_status": status, "tool": "update_crm", "note": f"Meeting booked: {res['time']}.",
                    "reason": "Write the outcome to the CRM."}
        return {"reply_status": status, "tool": "done", "reason": "Nothing more to do for this reply."}


def _gemini():
    """Real Gemini from backend/.env (tests blank the key in the shared settings; a fresh read gets it)."""
    key = Settings().gemini_api_key
    if not key:
        pytest.skip("GEMINI_API_KEY is not set in backend/.env")
    s = get_settings()
    s.gemini_api_key = key
    return build_provider(s)


@pytest.fixture()
def world(client, db, engine):
    s = get_settings()
    saved = s.agent_reply_domain
    s.agent_reply_domain = DOMAIN
    sender = use_sender(FakeSender())
    provider = StandInBrain() if os.environ.get("E2E_FAKE_AI") == "1" else _gemini()
    _brain.append(provider.model)
    inbox, cal = DummyInbox(), DummyGoogle()
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def tick(now=None):
        return agent.tick(factory, inbox=inbox, provider_factory=lambda: provider, sender_factory=lambda: sender,
                          now=now, calendar_factory=lambda: cal)

    yield {"client": client, "db": db, "sender": sender, "inbox": inbox, "cal": cal, "tick": tick}
    s.agent_reply_domain, s.gemini_api_key = saved, None


def start(w, name, person, email):
    domain = email.split("@")[1]
    d = new_draft(w["client"], w["db"], name=name, domain=domain, email=email)
    approve(w["client"], d)
    assert send(w["client"], d).status_code == 200
    db = w["db"]
    t = db.scalar(select(OutreachThread).where(OutreachThread.draft_id == d["id"]))
    t.prospect_name = person
    db.commit()
    return t.id


def reply(w, tid, body, when=None):
    db = w["db"]
    t = db.get(OutreachThread, tid)
    db.refresh(t)
    w["inbox"].reply(t, body, when or datetime.now(UTC))
    r = w["tick"]()
    assert not r.errors, r.errors


# ---------------------------------------------------------------------------- transcript


def _quote(text: str) -> str:
    return "\n".join("> " + line if line else ">" for line in text.strip().splitlines())


def record(w, tid, title: str, expected: str):
    db = w["db"]
    db.expire_all()
    t = db.get(OutreachThread, tid)
    c = db.get(Company, t.company_id)
    lines = [f"## {title}", "", f"**{t.prospect_name}** at **{c.name}** ({t.prospect_email})  ", f"Expected: {expected}", ""]
    for e in db.scalars(select(ThreadEvent).where(ThreadEvent.thread_id == tid).order_by(ThreadEvent.seq)):
        d = e.details or {}
        if e.kind == "email_out":
            lines += [f"**→ Agent emails** — {e.summary}", "", _quote(d.get("body", "")), ""]
        elif e.kind == "email_in":
            lines += [f"**← Prospect replies**", "", _quote(d.get("body", "")), ""]
        elif e.kind == "classified" and d.get("tool"):
            why = f" — _{d['reason']}_" if d.get("reason") else ""
            lines.append(f"- 🧠 Decision: reply is **{d.get('reply_status')}** → asks for `{d['tool']}`"
                         f"{' (' + d['date_time'] + ')' if d.get('date_time') else ''}"
                         f"{' (option ' + d['label'] + ')' if d.get('label') else ''}{why}")
        else:
            lines.append(f"- `{e.kind}` {e.summary}")
    st = t.state
    m = db.get(Meeting, t.meeting_id) if t.meeting_id else None
    lines += ["", "**Outcome**", "",
              f"| conversation | CRM stage | meeting | reply_status | meeting_status | reply_round | crm_logged |",
              "|---|---|---|---|---|---|---|",
              f"| {t.stage} | {c.pipeline_stage} | "
              f"{calendar.label(m.current_start, m.duration_minutes) if m else '—'} | {st['reply_status']} | "
              f"{st['meeting_status']} | {st['reply_round']} | {st['crm_logged']} |", ""]
    _sections.append("\n".join(lines))
    print("\n".join(lines))
    return t, c


@pytest.fixture(scope="module", autouse=True)
def _write_report():
    yield
    if _sections:
        head = (f"# Reply agent: mock end-to-end run\n\nRun {datetime.now(UTC):%Y-%m-%d %H:%M} UTC. Dummy "
                "companies, prospects, replies, mail, inbox and Google Calendar (Mon–Fri 10:00–18:00 IST open). Replies read by: "
                f"**{_brain[0] if _brain else 'Gemini'}**. Nothing was sent or booked.\n\n"
                "Regenerate: `E2E_MOCK=1 pytest tests/test_e2e_mock.py -s -p no:warnings`\n")
        REPORT.write_text(head + "\n" + "\n".join(_sections), encoding="utf-8")


# ---------------------------------------------------------------------------- scenarios


def test_1_interested_then_picks_a_time(world):
    tid = start(world, "Northwind Pay", "Priya Raman", "priya@northwindpay.example")
    reply(world, tid, "Hi Sam, thanks for this. Timing is good, we're kicking off SOC 2 next quarter. "
                      "Happy to have a quick call, what does your week look like?")
    reply(world, tid, "Option B works for me. See you then.")
    t, c = record(world, tid, "1 · Interested → offered times → picks one → booked",
                  "times offered, then option B booked in Google Calendar, CRM = meeting booked")
    assert t.stage == "booked" and c.pipeline_stage == "meeting_booked" and len(world["cal"].events) == 1


def test_2_not_interested(world):
    tid = start(world, "Quarry Health", "Marcus Lee", "marcus@quarryhealth.example")
    reply(world, tid, "Thanks, but we already went with Vanta last year and we're happy. Please take me off "
                      "your list.")
    t, c = record(world, tid, "2 · Not interested → lead closed", "no email back, conversation closed, "
                  "CRM = not interested")
    assert t.stage == "not_interested" and c.pipeline_stage == "not_interested" and not world["cal"].booked


def test_3_counter_proposes_then_books(world):
    tid = start(world, "Brightline Data", "Elena Varga", "elena@brightlinedata.example")
    reply(world, tid, "Sounds interesting. When could we talk?")
    reply(world, tid, "None of those slots work for me unfortunately, I'm travelling. Could we do Friday "
                      "afternoon instead, say around 3pm?")
    t = world["db"].get(OutreachThread, tid)
    world["db"].refresh(t)
    if t.stage == "times_offered":  # Friday 3pm was not open: new times were offered, she takes the first
        reply(world, tid, "The first one works, thanks.")
    t, c = record(world, tid, "3 · Interested → counter-proposes → new times → booked",
                  "Friday ~15:00 checked; booked directly if open, else nearest times offered and one booked")
    assert t.stage == "booked" and c.pipeline_stage == "meeting_booked" and t.state["reply_round"] >= 0


def test_4_goes_silent_after_times(world):
    tid = start(world, "Fennel Logistics", "Tom Becker", "tom@fennellogistics.example")
    reply(world, tid, "Could be useful. Send me a few times?")
    r = world["tick"](now=datetime.now(UTC) + timedelta(hours=73))  # 72 h follow-up window passes
    t, c = record(world, tid, "4 · Interested → times offered → goes silent → handed to the Growth Lead",
                  "after the 72 h window with no answer, handed off; CRM = needs follow-up")
    assert r.timed_out == 1 and t.stage == "handed_off" and c.pipeline_stage == "needs_follow_up"


def test_5_booked_then_asks_to_move(world):
    tid = start(world, "Atlas Freight", "Sara Okafor", "sara@atlasfreight.example")
    reply(world, tid, "Yes, let's talk. Send over some times.")
    reply(world, tid, "A is perfect.")
    t = world["db"].get(OutreachThread, tid)
    world["db"].refresh(t)
    first = world["db"].get(Meeting, t.meeting_id).current_start
    later = (first + timedelta(days=1)).astimezone(calendar.tz())
    reply(world, tid, f"Something came up, sorry. Could we move it to the same time the next day, "
                      f"{later:%A %d %B} at {later:%H:%M}?")
    t, c = record(world, tid, "5 · Booked → asks to move it → moved (same event, new time)",
                  "the meeting moves a day later; the same Google Calendar event gets the new time")
    m = world["db"].get(Meeting, t.meeting_id)
    assert t.stage == "booked" and m.current_start != first and m.original_start == first
    assert world["cal"].moves == 1 and len(world["cal"].events) == 1


def test_6_out_of_office(world):
    tid = start(world, "Kestrel Labs", "Ravi Shah", "ravi@kestrellabs.example")
    reply(world, tid, "I am out of the office until 5 January with limited access to email. For urgent "
                      "matters please contact ops@kestrellabs.example.")
    t, c = record(world, tid, "6 · Out-of-office auto-reply → handed to the Growth Lead",
                  "not treated as interest or a no; handed off for a person to decide")
    assert t.stage in ("handed_off", "awaiting_reply") and not world["cal"].booked
