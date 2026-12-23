"""Reply agent (Outreach to Meeting), checked against the Session 4 brief.

The model is scripted (FakeProvider): each step returns the tool it asks for, as Gemini would. Everything the
code does with that request — the gate, the tools, the retry table, the state object, the CRM — is real, against
a real database. Resend's inbox and the mail sender are fakes.
"""

from __future__ import annotations

import itertools
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import sessionmaker

from app.agent import calendar, engine as agent, google_calendar
from app.agent.inbox import InboundEmail, get_inbox_factory, html_to_text, reply_token, strip_quoted
from app.agent.tools import RETRY_TABLE, TOOLS, decide_failure
from app.core.config import get_settings
from app.main import app
from app.models import Company, Meeting, OutreachThread, ThreadEvent
from app.outreach.sender import SendResult
from app.qualification.llm import LLMUnavailableError
from tests.fakellm import FakeProvider, failing
from tests.test_outreach import FakeSender, _wire, approve, new_draft, send, use_ai, use_sender  # noqa: F401

DOMAIN = "in.sprinto.example"
PROSPECT = "dana@ledgerline.example"
OK = SendResult(True, "<out@sprinto.example>", None)
_ids = itertools.count(1)


@pytest.fixture(autouse=True)
def _agent_settings():
    s = get_settings()
    saved = s.agent_reply_domain, s.agent_max_slot_rounds, s.agent_max_steps
    s.agent_reply_domain = DOMAIN
    yield s
    s.agent_reply_domain, s.agent_max_slot_rounds, s.agent_max_steps = saved
    app.dependency_overrides.pop(get_inbox_factory, None)


class FakeInbox:
    def __init__(self):
        self.emails: list[InboundEmail] = []

    def reply(self, t, body: str, *, sender: str = PROSPECT, to: str | None = None):
        self.emails.append(InboundEmail(
            id=f"in-{next(_ids)}", sender=sender, to=(to or f"r-{t.reply_token}@{DOMAIN}",),
            subject="Re: SOC 2 readiness at Ledgerline", received_at=datetime.now(UTC),
            message_id=f"<reply-{next(_ids)}@ledgerline.example>", body=body))

    def recent(self):
        return list(self.emails)

    def fetch(self, email):
        return email


def ask(reply_status, tool, **kw):
    """One model decision: what the reply means and which tool it asks for."""
    return lambda _p: {"reply_status": reply_status, "tool": tool, "quote": "", "reason": f"{tool}", **kw}


def model(*steps):
    return FakeProvider(*steps)


def local(dt: datetime) -> str:
    return dt.astimezone(calendar.tz()).strftime("%Y-%m-%dT%H:%M")


def a_working_slot(hour=15, minute=0, days_out=3) -> datetime:
    """A free working-hours time a few days out (the prospect's 'Thursday at 3')."""
    now = datetime.now(UTC)
    for c in calendar.candidates(now):
        lt = c.start.astimezone(calendar.tz())
        if c.start > now + timedelta(days=days_out) and (lt.hour, lt.minute) == (hour, 0):
            return (lt.replace(minute=minute)).astimezone(UTC)
    raise AssertionError("no candidate")


@pytest.fixture()
def world(client, db, engine):
    sender = use_sender(FakeSender(OK))
    d = new_draft(client, db)
    approve(client, d)
    assert send(client, d).status_code == 200
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    class W:
        pass
    w = W()
    w.client, w.db, w.sender, w.inbox = client, db, sender, FakeInbox()
    w.thread = lambda: db.scalar(select(OutreachThread).execution_options(populate_existing=True))
    w.state = lambda: w.thread().state
    w.company = lambda: db.scalar(select(Company).execution_options(populate_existing=True))
    w.events = lambda: [e.kind for e in db.scalars(select(ThreadEvent).order_by(ThreadEvent.seq))]
    w.summaries = lambda: [e.summary for e in db.scalars(select(ThreadEvent).order_by(ThreadEvent.seq))]

    def run(provider=None, now=None):
        return agent.tick(factory, inbox=w.inbox, provider_factory=lambda: provider or model(ask("unclear", "done")),
                          sender_factory=lambda: w.sender, now=now)
    w.run = run

    def say(body, *steps):
        w.inbox.reply(w.thread(), body)
        return run(model(*steps))
    w.say = say
    return w


def interested(w):
    w.say("Sounds useful, happy to chat. When are you free?",
          ask("interested", "check_calendar"), ask("interested", "propose_time"), ask("interested", "done"))
    return w.thread()


# ============================================================================ Sequence 1: send & wait


def test_checkpoint_1_after_send_email(world):
    t = world.thread()
    assert world.sender.sent[0]["reply_to"] == f"r-{t.reply_token}@{DOMAIN}" == t.reply_to
    assert not world.sender.sent[0].get("attachments")  # no calendar, no times in the cold email
    assert {k: t.state[k] for k in ("reply_status", "calendar_checked", "times_proposed", "reply_round",
                                    "meeting_status", "crm_logged")} == {
        "reply_status": "no_reply", "calendar_checked": False, "times_proposed": [], "reply_round": 0,
        "meeting_status": "unscheduled", "crm_logged": False}
    assert (t.sequence, t.stage) == (1, "awaiting_reply") and world.company().pipeline_stage == "contacted"


def test_not_interested_is_logged_and_ends(world):
    world.say("Not for us, please remove me.", ask("not_interested", "update_crm", note="Declined."),
              ask("not_interested", "done"))
    t, st = world.thread(), world.state()
    assert (t.stage, st["reply_status"], st["crm_logged"]) == ("not_interested", "not_interested", True)
    assert world.company().pipeline_stage == "not_interested" and len(world.sender.sent) == 1


def test_no_reply_ends_after_the_follow_up_window(world):
    r = world.run(now=datetime.now(UTC) + timedelta(hours=121))
    assert (r.timed_out, world.thread().stage, world.company().pipeline_stage) == (1, "no_reply", "no_reply")


def test_unclear_reply_goes_to_the_growth_lead(world):
    world.say("I'm out of office until January.", ask("unclear", "hand_off", reason="Out of office."))
    assert world.thread().stage == "handed_off" and world.company().pipeline_stage == "needs_follow_up"
    assert world.state()["reply_status"] == "unclear"  # what the reply meant survives the hand-off


# ============================================================================ Sequence 2: schedule the call


def test_checkpoints_3_and_4_interested_checks_calendar_then_proposes(world):
    t = interested(world)
    st = t.state
    assert (st["reply_status"], st["calendar_checked"], st["reply_round"], st["meeting_status"]) == (
        "interested", True, 0, "pending_confirmation")
    assert [o["label"] for o in st["times_proposed"]] == ["A", "B", "C"]
    assert (t.sequence, t.stage) == (2, "times_offered")
    times = world.sender.sent[-1]
    assert times["headers"]["In-Reply-To"].startswith("<reply-")  # threads under the prospect's reply
    assert all(o["text"] in times["body"] for o in st["times_proposed"])
    assert st["crm_logged"] and world.company().pipeline_stage == "interested"


def test_checkpoints_6_and_7_confirm_books_sends_invite_and_logs(world):
    t = interested(world)
    chosen = t.state["times_proposed"][1]
    world.say("B works for me.", ask("interested", "book_meeting", label="B"),
              ask("interested", "update_crm", note="Booked."), ask("interested", "done"))
    t, st = world.thread(), world.state()
    m = world.db.get(Meeting, t.meeting_id)
    assert (t.stage, st["meeting_status"], st["crm_logged"]) == ("booked", "confirmed", True)
    assert m.current_start == datetime.fromisoformat(chosen["start"]) and m.booked_by == "Reply agent"
    (invite,) = world.sender.sent[-1]["attachments"]
    ics = invite.content.decode()
    assert "METHOD:REQUEST" in ics and f"mailto:{PROSPECT}" in ics and "SEQUENCE:0" in ics
    assert world.company().pipeline_stage == "meeting_booked"


def test_crm_is_written_even_when_the_model_forgets_update_crm(world):
    interested(world)
    world.say("A please.", ask("interested", "book_meeting", label="A"), ask("interested", "done"))
    assert world.state()["crm_logged"] and world.company().pipeline_stage == "meeting_booked"


def test_does_thursday_at_3_work_checks_that_time_and_books_it(world):
    thursday_3 = a_working_slot()
    world.say("Does Thursday at 3 work?", ask("interested", "check_calendar", date_time=local(thursday_3)),
              ask("interested", "book_meeting", date_time=local(thursday_3)), ask("interested", "done"))
    t = world.thread()
    assert t.stage == "booked" and world.db.get(Meeting, t.meeting_id).current_start == thursday_3
    assert any("→ free" in s for s in world.summaries())


def test_proposed_time_that_is_busy_gets_the_nearest_free_times(world):
    thursday_3 = a_working_slot()
    interested(world)  # holds three other times for Dana; book one of them for someone else's clash
    world.db.add(Meeting(person_name="Other", person_email="o@x.example", title="Busy", original_start=thursday_3,
                         current_start=thursday_3, duration_minutes=30, status="scheduled", booked_by="me"))
    world.db.commit()
    world.say("None of those. Does Thursday at 3 work?",
              ask("counter_proposed", "book_meeting", date_time=local(thursday_3)),  # refused: not checked
              ask("counter_proposed", "check_calendar", date_time=local(thursday_3)))  # busy: times go out by rule
    st, summaries = world.state(), world.summaries()
    assert any("→ busy" in s for s in summaries) and any(s.startswith("Refused book meeting") for s in summaries)
    assert thursday_3.isoformat() not in [o["start"] for o in st["times_proposed"]]
    assert world.thread().stage == "times_offered"


def test_checkpoint_5_counter_proposal_never_repeats_rejected_times(world):
    first = {o["start"] for o in interested(world).state["times_proposed"]}
    world.say("None of those work, sorry.", ask("counter_proposed", "check_calendar"),
              ask("counter_proposed", "propose_time"), ask("counter_proposed", "done"))
    st = world.state()
    assert (st["reply_status"], st["reply_round"], st["calendar_checked"]) == ("counter_proposed", 1, True)
    assert set(st["times_rejected"]) == first
    assert not first & {o["start"] for o in st["times_proposed"]}


def test_round_cap_hands_off_instead_of_looping(world, _agent_settings):
    _agent_settings.agent_max_slot_rounds = 2
    interested(world)
    for body in ("Not those.", "Still no."):
        world.say(body, ask("counter_proposed", "check_calendar"), ask("counter_proposed", "propose_time"),
                  ask("counter_proposed", "done"))
    t = world.thread()
    assert t.stage == "handed_off" and "2 rounds" in t.outcome_note


def test_goes_silent_hands_off_after_the_window(world):
    interested(world)
    world.run(now=datetime.now(UTC) + timedelta(hours=73))
    assert world.thread().stage == "handed_off" and "went silent" in world.thread().outcome_note


def test_push_to_315_instead_of_3_moves_the_booked_meeting(world):
    three = a_working_slot()
    world.say("Thursday at 3 works.", ask("interested", "check_calendar", date_time=local(three)),
              ask("interested", "book_meeting", date_time=local(three)), ask("interested", "done"))
    quarter_past = three + timedelta(minutes=15)
    world.say("Hey, running 10 min late, can we push to 3:15 instead of 3?",
              ask("interested", "check_calendar", date_time=local(quarter_past)),
              ask("interested", "book_meeting", date_time=local(quarter_past)), ask("interested", "done"))
    t = world.thread()
    m = world.db.get(Meeting, t.meeting_id)
    assert (m.original_start, m.current_start) == (three, quarter_past) and t.stage == "booked"
    assert "SEQUENCE:1" in world.sender.sent[-1]["attachments"][0].content.decode()  # updates the same event
    assert world.db.scalar(select(Meeting.id).where(Meeting.id != m.id)) is None  # moved, not duplicated


# ============================================================================ the gate: the model asks, code decides


def test_gate_refuses_tools_out_of_order_and_feeds_the_refusal_back(world):
    provider = model(ask("interested", "propose_time"), ask("interested", "check_calendar"),
                     ask("interested", "propose_time"), ask("interested", "done"))
    world.inbox.reply(world.thread(), "Happy to chat.")
    world.run(provider)
    assert "run check_calendar first" in provider.calls[1]  # the refusal folds back into the next prompt
    assert world.thread().stage == "times_offered"


def test_a_label_that_was_never_offered_is_not_booked(world):
    interested(world)
    world.say("Let's do option F.", ask("interested", "book_meeting", label="F"),
              ask("unclear", "hand_off", reason="Asked for an option that does not exist."))
    assert world.thread().meeting_id is None and world.thread().stage == "handed_off"


def test_step_cap_ends_a_model_that_never_stops(world, _agent_settings):
    _agent_settings.agent_max_steps = 3
    world.say("Hi", ask("interested", "propose_time"))  # refused every time, and it repeats forever
    assert world.thread().stage == "handed_off" and "after 3 steps" in world.thread().outcome_note


def test_tool_descriptions_follow_the_four_rules():
    for name, desc in TOOLS.items():
        if name == "done":
            continue
        assert "Use " in desc and "Do not use" in desc and "Returns:" in desc, name
    assert "30 days" in TOOLS["check_calendar"] and "free / busy" in TOOLS["check_calendar"]


# ============================================================================ the retry table


def test_retry_table_matches_the_two_question_grid():
    assert decide_failure("send_email", transient=True, failures_so_far=2) == "skip"
    assert decide_failure("check_calendar", transient=True, failures_so_far=2) == "retry"
    assert decide_failure("check_calendar", transient=True, failures_so_far=3) == "escalate"
    assert decide_failure("update_crm", transient=False, failures_so_far=0) == "escalate"
    assert decide_failure("book_meeting", transient=False, failures_so_far=0) == "abort"
    assert RETRY_TABLE["check_calendar"].retries == 3


def test_book_meeting_timeout_resumes_only_that_step(world):
    world.sender.results = [OK, OK, SendResult(False, None, "timeout", transient=True), OK]
    interested(world)
    world.say("B works.", ask("interested", "book_meeting", label="B"), ask("interested", "done"))
    st = world.state()
    assert st["pending"]["tool"] == "book_meeting" and st["failures"]["book_meeting"] == 1
    assert world.thread().stage == "times_offered" and world.thread().meeting_id is None
    provider = model(ask("unclear", "done"))
    r = world.run(provider)  # next tick: only book_meeting runs again, the model is not asked
    t = world.thread()
    assert r.resumed == 1 and not provider.calls and t.stage == "booked" and t.state["pending"] is None
    assert world.company().pipeline_stage == "meeting_booked"


def test_invite_rejected_aborts_without_a_meeting(world):
    world.sender.results = [OK, OK, SendResult(False, None, "address rejected", transient=False)]
    interested(world)
    world.say("B works.", ask("interested", "book_meeting", label="B"), ask("interested", "done"))
    t = world.thread()
    assert t.stage == "handed_off" and t.outcome_note.startswith("Aborted") and t.meeting_id is None


def test_calendar_unreachable_retries_three_times_then_escalates(world, monkeypatch):
    def down(*_a, **_k):
        raise OperationalError("select", {}, Exception("calendar down"))
    monkeypatch.setattr(calendar, "check_calendar", down)
    world.say("Happy to chat.", ask("interested", "check_calendar"))
    for _ in range(3):
        assert world.state()["pending"]["tool"] == "check_calendar"
        world.run()
    t = world.thread()
    assert t.stage == "handed_off" and "check calendar failed" in t.outcome_note


def test_times_email_refused_escalates(world, _agent_settings):
    _agent_settings.outreach_send_mode = "test_only"  # restored by _wire; Dana is not a test address
    interested(world)
    assert world.thread().stage == "handed_off" and len(world.sender.sent) == 1


def test_gemini_down_before_any_action_leaves_the_reply_unread(world):
    world.inbox.reply(world.thread(), "Happy to talk.")
    r = world.run(FakeProvider(failing(LLMUnavailableError("down"))))
    assert r.replies_processed == 0 and "read again" in r.errors[0] and "email_in" not in world.events()
    world.run(model(ask("interested", "check_calendar"), ask("interested", "propose_time"),
                    ask("interested", "done")))
    assert world.thread().stage == "times_offered"


def test_gemini_down_after_times_were_sent_keeps_what_happened(world):
    world.inbox.reply(world.thread(), "Happy to talk.")
    world.run(FakeProvider(ask("interested", "check_calendar"), ask("interested", "propose_time"),
                           failing(LLMUnavailableError("down"))))
    assert world.thread().stage == "times_offered" and world.state()["crm_logged"]


# ============================================================================ inbox hygiene and storage


def test_each_reply_is_processed_once(world):
    world.inbox.reply(world.thread(), "Happy to talk.")
    provider = model(ask("interested", "check_calendar"), ask("interested", "propose_time"),
                     ask("interested", "done"))
    world.run(provider)
    world.run(provider)
    assert len(provider.calls) == 1 and world.events().count("email_in") == 1


def test_reply_to_an_ended_conversation_is_kept_not_acted_on(world):
    world.say("No thanks.", ask("not_interested", "done"))
    provider = model(ask("interested", "check_calendar"))
    world.inbox.reply(world.thread(), "Actually, maybe later.")
    world.run(provider)
    assert not provider.calls and world.thread().stage == "not_interested"


def test_unknown_sender_is_ignored(world):
    world.inbox.reply(world.thread(), "Hello", sender="stranger@else.example", to=f"hello@{DOMAIN}")
    assert world.run().unmatched == 1 and world.thread().stage == "awaiting_reply"


def test_thread_events_are_append_only(world):
    with pytest.raises(DBAPIError, match="append-only"):
        world.db.execute(text("UPDATE thread_events SET summary = 'x'"))
    world.db.rollback()


# ============================================================================ API


def test_conversation_api_shows_state_tools_and_take_over(world):
    interested(world)
    (item,) = world.client.get("/api/v1/agent/conversations").json()["items"]
    d = world.client.get(f"/api/v1/agent/conversations/{item['id']}").json()
    assert d["state"]["meeting_status"] == "pending_confirmation" and len(d["offered_slots"]) == 3
    assert {c["name"] for c in d["tools"]} >= {"check_calendar", "propose_time", "book_meeting", "update_crm"}
    assert d["events"][0]["kind"] == "email_out"
    assert world.client.post(f"/api/v1/agent/conversations/{item['id']}/take-over", json={}).json()["stage"] == \
        "handed_off"
    assert world.client.post(f"/api/v1/agent/conversations/{item['id']}/take-over", json={}).status_code == 409


def test_check_replies_endpoint_runs_the_agent(world):
    app.dependency_overrides[get_inbox_factory] = lambda: (lambda: world.inbox)
    world.inbox.reply(world.thread(), "Happy to chat.")
    use_ai(model(ask("interested", "check_calendar"), ask("interested", "propose_time"), ask("interested", "done")))
    body = world.client.post("/api/v1/agent/check-replies").json()
    assert body["replies_processed"] == 1 and body["threads"]["items"][0]["stage"] == "times_offered"


def test_check_replies_without_a_receiving_domain_explains_the_setup(world, _agent_settings):
    _agent_settings.agent_reply_domain = None
    body = world.client.post("/api/v1/agent/check-replies").json()
    assert "AGENT_REPLY_DOMAIN" in body["errors"][0] and body["replies_processed"] == 0


def test_calendar_endpoint_and_404(world):
    assert len(world.client.get("/api/v1/agent/calendar").json()["next_free"]) == 6
    assert world.client.get("/api/v1/agent/conversations/00000000-0000-0000-0000-000000000000").status_code == 404


# ============================================================================ pure helpers


def test_check_calendar_date_rules(db):
    now = datetime.now(UTC)
    ok = a_working_slot()
    assert calendar.check_time(db, ok, now=now)[0] == "free"
    assert calendar.check_time(db, now + timedelta(days=31), now=now)[0] == "not_bookable"
    assert calendar.check_time(db, ok.replace(hour=1), now=now)[0] == "busy"  # 06:30 IST: outside hours
    for s in calendar.candidates(now):
        lt = s.start.astimezone(calendar.tz())
        assert lt.weekday() < 5 and lt.hour >= 10 and (lt + timedelta(minutes=30)).hour <= 18


def test_weekends_have_their_own_free_hours(world, monkeypatch):
    s = get_settings()
    for k, v in {"workdays": "mon,tue,wed,thu,fri,sat,sun", "day_start": "15:00", "day_end": "17:00",
                 "weekend_start": "11:00", "weekend_end": "13:00"}.items():
        monkeypatch.setattr(s, f"calendar_{k}", v)
    assert calendar.hours_text() == "weekdays from 3 pm to 5 pm and weekends from 11 am to 1 pm"
    now, seen = datetime.now(UTC), {True: set(), False: set()}
    for c in calendar.candidates(now):
        lt = c.start.astimezone(calendar.tz())
        seen[lt.weekday() >= 5].add(f"{lt:%H:%M}")
        assert calendar.check_time(world.db, c.start, now=now)[0] == "free"
    assert seen == {True: {"11:00", "11:30", "12:00", "12:30"}, False: {"15:00", "15:30", "16:00", "16:30"}}
    day = next(c.start.astimezone(calendar.tz()) for c in calendar.candidates(now)[8:] if
               c.start.astimezone(calendar.tz()).weekday() >= 5)
    assert calendar.check_time(world.db, day.replace(hour=15).astimezone(UTC), now=now)[0] == "busy"
    world.say("Happy to talk.", ask("interested", "check_calendar"))
    body = world.sender.sent[-1]["body"]
    assert "I'm free on weekdays from 3 pm to 5 pm and weekends from 11 am to 1 pm (IST)" in body


def test_reply_token_and_body_cleanup():
    assert reply_token((f"r-abc123def456@{DOMAIN}",), DOMAIN) == "abc123def456"
    assert reply_token(("r-abc123def456@other.example",), DOMAIN) is None
    assert strip_quoted("Tuesday works.\n\nOn Mon, Sam wrote:\n> Hi Dana") == "Tuesday works."
    assert html_to_text("<p>B works&nbsp;for me</p><style>x{}</style>") == "B works\xa0for me"


# ============================================================================ Google Calendar


class FakeGoogle:
    """Google Calendar as the agent sees it: other appointments, and the agent's own events by id."""

    def __init__(self, other=(), *, fail: list | None = None):
        self.other = [(x, x + timedelta(minutes=30)) for x in other]
        self.fail = list(fail or [])
        self.events: dict[str, tuple[datetime, datetime]] = {}
        self.moves = 0

    def busy(self, start, end):
        return [(a, b) for a, b in [*self.other, *self.events.values()] if a < end and start < b]

    def book(self, *, event_id, start, minutes, moving=None, **_):
        if self.fail and (exc := self.fail.pop(0)):
            raise exc
        end = start + timedelta(minutes=minutes)
        if google_calendar.without(self.busy(start, end), moving):
            raise google_calendar.SlotTaken("Something else is on the calendar at that time.", transient=False)
        self.moves += event_id in self.events
        self.events[event_id] = (start, end)
        return google_calendar.Booking(event_id, "https://meet.example/join")

    @property
    def starts(self):
        return [a for a, _ in self.events.values()]


def with_google(world, cal):
    def run(provider=None, now=None):
        factory = sessionmaker(bind=world.db.get_bind(), autoflush=False, expire_on_commit=False)
        return agent.tick(factory, inbox=world.inbox, provider_factory=lambda: provider or model(ask("unclear", "done")),
                          sender_factory=lambda: world.sender, now=now, calendar_factory=lambda: cal)
    world.run = run
    world.say = lambda body, *steps: (world.inbox.reply(world.thread(), body), run(model(*steps)))[1]
    return cal


def refused(transient=False):
    return google_calendar.CalendarError("Google said no.", transient=transient)


def test_google_times_that_are_busy_are_never_offered(world):
    first = [c.start for c in calendar.candidates(datetime.now(UTC))][:20]
    cal = with_google(world, FakeGoogle(first))
    interested(world)
    offered = {datetime.fromisoformat(o["start"]) for o in world.state()["times_proposed"]}
    assert len(offered) == 3 and not offered & set(first) and not cal.events


def test_google_books_and_sends_the_invite(world):
    cal = with_google(world, FakeGoogle())
    chosen = interested(world).state["times_proposed"][0]
    world.say("A works.", ask("interested", "book_meeting", label="A"))
    t, st = world.thread(), world.state()
    assert cal.starts == [datetime.fromisoformat(chosen["start"])] and st["calendar_event"] in cal.events
    confirmation = world.sender.sent[-1]
    assert not confirmation.get("attachments") and "meet.example/join" in confirmation["body"]
    assert t.stage == "booked" and world.company().pipeline_stage == "meeting_booked"


def test_google_busy_at_3_offers_the_nearest_times(world):
    three = a_working_slot(15)
    cal = with_google(world, FakeGoogle([three]))
    world.say("Does Thursday at 3 work?", ask("interested", "check_calendar", date_time=local(three)))
    assert any("→ busy" in x for x in world.summaries()) and not cal.events
    assert three.isoformat() not in [o["start"] for o in world.state()["times_proposed"]]


def test_google_move_changes_the_same_event(world):
    three, four = a_working_slot(15), a_working_slot(16)
    cal = with_google(world, FakeGoogle())
    world.say("Thursday at 3?", ask("interested", "check_calendar", date_time=local(three)))
    first = world.state()["calendar_event"]
    world.say("Can we make it 4 instead?", ask("interested", "check_calendar", date_time=local(four)))
    assert world.state()["calendar_event"] == first and cal.starts == [four] and cal.moves == 1
    m = world.db.get(Meeting, world.thread().meeting_id)
    assert (m.original_start, m.current_start) == (three, four)


def test_google_time_taken_since_it_was_offered_is_busy_not_a_failure(world):
    cal = with_google(world, FakeGoogle())
    chosen = interested(world).state["times_proposed"][1]
    at = datetime.fromisoformat(chosen["start"])
    cal.other.append((at, at + timedelta(minutes=30)))  # added to the calendar meanwhile
    world.say("B works.", ask("interested", "book_meeting", label="B"))
    assert chosen["start"] in world.state()["times_rejected"] and world.thread().stage == "times_offered"


def test_google_timeout_retries_the_booking(world):
    cal = with_google(world, FakeGoogle())
    interested(world)
    cal.fail = [refused(transient=True)]
    world.say("B please.", ask("interested", "book_meeting", label="B"))
    assert world.state()["pending"]["tool"] == "book_meeting" and not cal.events
    world.run()
    assert world.thread().stage == "booked" and len(cal.events) == 1


def test_google_refusing_a_booking_sends_our_own_invite(world):
    cal = with_google(world, FakeGoogle())
    interested(world)
    cal.fail = [refused()]
    world.say("B please.", ask("interested", "book_meeting", label="B"))
    assert world.thread().stage == "booked" and not cal.events and world.sender.sent[-1]["attachments"]


def test_no_times_are_offered_when_google_cannot_be_read(world):
    cal = with_google(world, FakeGoogle())
    cal.busy = lambda *_: (_ for _ in ()).throw(refused())
    before = len(world.sender.sent)
    world.say("Happy to talk.", ask("interested", "check_calendar"), ask("unclear", "hand_off", reason="No calendar."))
    assert world.thread().stage == "handed_off" and len(world.sender.sent) == before


class GoogleApi:
    """Google's API for the real client: remembers events, can lose an answer after doing the work."""

    def __init__(self):
        self.events, self.other, self.seen, self.tokens, self.lose = {}, [], [], 0, False

    def __call__(self, req: httpx.Request):
        path, body = req.url.path, req.content
        if req.url.host == "oauth2.googleapis.com":
            self.tokens += 1
            return httpx.Response(200, json={"access_token": f"tok{self.tokens}", "expires_in": 3600})
        self.seen.append(req.method)
        if path.endswith("/freeBusy"):
            spans = [(e["start"]["dateTime"], e["end"]["dateTime"]) for e in self.events.values()] + self.other
            return httpx.Response(200, json={"calendars": {"primary": {"busy": [
                {"start": a, "end": b} for a, b in spans]}}})
        if req.method == "GET":
            e = self.events.get(path.rsplit("/", 1)[1])
            return httpx.Response(200, json=e) if e else httpx.Response(404, json={"error": {"message": "Not Found"}})
        assert req.url.params["sendUpdates"] == "all" and req.url.params["conferenceDataVersion"] == "1"
        data = json.loads(body)
        if req.method == "POST":
            if data["id"] in self.events:
                return httpx.Response(409, json={"error": {"message": "exists"}})
            assert data["conferenceData"]["createRequest"]["conferenceSolutionKey"]["type"] == "hangoutsMeet"
            self.events[data["id"]] = {**data, "hangoutLink": "https://meet.google.com/x"}
        else:
            self.events[path.rsplit("/", 1)[1]].update(data)
        if self.lose:
            self.lose = False
            raise httpx.ReadTimeout("lost")
        return httpx.Response(200, json=self.events[data.get("id") or path.rsplit("/", 1)[1]])


def google_client(api):
    return google_calendar.GoogleCalendar(client_id="i", client_secret="s", refresh_token="r",
                                          transport=httpx.MockTransport(api))


def test_google_client_books_moves_and_survives_a_lost_answer():
    api, start = GoogleApi(), datetime(2027, 1, 5, 9, 30, tzinfo=UTC)
    c = google_client(api)
    kw = dict(event_id="abc123", minutes=30, title="Call", description="d", name="Dana", email=PROSPECT,
              timezone="Asia/Kolkata")
    api.lose = True
    with pytest.raises(google_calendar.CalendarError) as lost:
        c.book(start=start, **kw)
    assert lost.value.transient
    assert c.book(start=start, **kw).join_url == "https://meet.google.com/x" and len(api.events) == 1
    later = start + timedelta(minutes=15)
    api.lose = True
    for _ in range(2):  # the move's answer is lost too, then the same move is asked for again
        try:
            c.book(start=later, moving=(start, start + timedelta(minutes=30)), **kw)
        except google_calendar.CalendarError as exc:
            assert exc.transient
    assert len(api.events) == 1 and api.events["abc123"]["start"]["dateTime"] == "2027-01-05T09:45:00Z"
    api.other = [("2027-01-05T10:15:00Z", "2027-01-05T10:45:00Z")]  # right after it: moving again would clash
    with pytest.raises(google_calendar.SlotTaken):
        c.book(start=later + timedelta(minutes=15), moving=(later, later + timedelta(minutes=30)), **kw)
    assert api.tokens == 1  # one sign-in for all of it


@pytest.mark.parametrize("status,body,transient", [
    (429, {}, True), (503, {}, True), (404, {"error": {"message": "x"}}, False),
    (403, {"error": {"errors": [{"reason": "rateLimitExceeded"}]}}, True),
    (403, {"error": {"errors": [{"reason": "insufficientPermissions"}]}}, False)])
def test_google_errors_worth_retrying(status, body, transient):
    def answer(req):
        if req.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "t"})
        return httpx.Response(status, json=body)
    with pytest.raises(google_calendar.CalendarError) as exc:
        google_client(answer).busy(datetime.now(UTC), datetime.now(UTC) + timedelta(days=1))
    assert exc.value.transient is transient


def test_google_expired_sign_in_and_unreadable_calendar_are_said_plainly():
    now = datetime.now(UTC)
    with pytest.raises(google_calendar.CalendarError, match="google_connect"):
        google_client(lambda _r: httpx.Response(400, json={"error": "invalid_grant"})).busy(now, now)

    def unreadable(req):
        if req.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "t"})
        return httpx.Response(200, json={"calendars": {"primary": {"errors": [{"reason": "notFound"}], "busy": []}}})
    with pytest.raises(google_calendar.CalendarError):  # never "free" when it could not look
        google_client(unreadable).busy(now, now)


def test_ics_invite_is_a_complete_calendar():
    ics = calendar.ics_invite(uid="x@y", start=datetime(2027, 1, 5, 9, tzinfo=UTC), minutes=30, title="Call",
                              description="d", organizer_name="Sam", organizer_email="s@x.example",
                              attendee_name="Dana", attendee_email=PROSPECT)
    assert ics.rstrip().endswith("END:VEVENT\r\nEND:VCALENDAR") and "SEQUENCE:0" in ics


def test_the_poller_checks_every_second_and_slows_down_only_after_errors():
    from app.agent.engine import Poller
    p = Poller(lambda: None, 1)
    assert [p.wait_after(n) for n in (0, 1, 2, 3, 4, 5, 50)] == [1, 5, 10, 20, 40, 60, 60]
    assert Poller(lambda: None, 300).wait_after(1) == 300  # never faster than the chosen interval


@pytest.mark.parametrize("again", ["propose_time", "answer"])
def test_the_same_email_is_never_sent_twice_in_one_turn(world, again):
    """Seen live: the model asked for propose_time twice and the prospect got the same times twice."""
    kw = {"answer": "Sprinto automates compliance certification. Would a short call help?"} if again == "answer" else {}
    status = "needs_info" if again == "answer" else "interested"
    before = len(world.sender.sent)
    world.say("Sounds good", ask(status, "check_calendar"), ask(status, again, **kw),
              ask(status, again, **kw), ask(status, again, **kw))
    assert len(world.sender.sent) == before + 1
    assert world.thread().stage != "handed_off"


def test_a_repeated_booking_request_books_once(world):
    interested(world)
    before = len(world.sender.sent)
    world.say("A works", ask("interested", "book_meeting", label="A"), ask("interested", "book_meeting", label="A"))
    assert len(world.sender.sent) == before + 1 and world.thread().state["meeting_status"] == "confirmed"


@pytest.mark.parametrize("answer,kept", [
    ("Sprinto automates SOC 2 evidence collection.", True), ("Pricing depends on your size.", False), (None, False)])
def test_a_question_is_answered_in_the_same_email_as_the_times(world, answer, kept):
    before = len(world.sender.sent)
    world.say("What does it do, and when could we talk?", ask("interested", "check_calendar", answer=answer))
    body = world.sender.sent[-1]["body"]
    assert len(world.sender.sent) == before + 1 and "A)" in body
    assert ("evidence collection" in body) is kept and "Pricing" not in body


@pytest.mark.parametrize("text,claim", [
    ("Pricing depends on your company's size.", True), ("The cost is based on the frameworks.", True),
    ("Our Growth Lead covers pricing on the call.", False), ("It connects to your systems.", False)])
def test_claims_about_the_price_are_caught(text, claim):
    assert agent._not_in_facts(text) is claim


def test_one_model_call_is_enough_from_the_reply_to_the_booking(world):
    """Speed: after the calendar answered, the next step follows from the rules, so the model is not asked again."""
    world.inbox.reply(world.thread(), "Does Thursday at 3 work?")
    provider = model(ask("interested", "check_calendar", date_time=local(a_working_slot())))
    world.run(provider)
    assert len(provider.calls) == 1 and world.thread().stage == "booked"
    assert world.state()["crm_logged"] and world.company().pipeline_stage == "meeting_booked"


def test_a_question_with_a_free_time_is_left_to_the_model(world):
    """Not clearly a yes: the rules must not book on their own."""
    world.inbox.reply(world.thread(), "Is Thursday at 3 even possible? What is this about?")
    provider = model(ask("needs_info", "check_calendar", date_time=local(a_working_slot())),
                     ask("needs_info", "answer", answer="Sprinto automates SOC 2 work. Shall we talk then?"))
    world.run(provider)
    assert len(provider.calls) == 2 and world.thread().meeting_id is None


def test_the_model_is_given_full_dates_with_the_year(world):
    """Seen in the evals: "Friday at the same time" became a Friday of the year before."""
    three = a_working_slot(15)
    world.say("Thursday at 3?", ask("interested", "check_calendar", date_time=local(three)))
    provider = model(ask("unclear", "done"))
    world.inbox.reply(world.thread(), "Can we do the next day instead?")
    world.run(provider)
    seen = json.loads(provider.calls[0])
    assert seen["booked_meeting"]["date_time"] == three.astimezone(calendar.tz()).strftime("%Y-%m-%dT%H:%M")
    today = datetime.now(calendar.tz())
    assert list(seen["dates"].values())[:2] == [f"{today:%Y-%m-%d}", f"{today + timedelta(days=1):%Y-%m-%d}"]
    assert len(seen["dates"]) == 15
