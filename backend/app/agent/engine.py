"""The reply agent: everything after "Send", as a LangGraph state machine.

    Sequence 1 — Send & Wait     cold email ─► what comes back?  interested ─► Sequence 2
                                                                  not interested ─► update_crm, end
                                                                  no reply (window) ─► end
    Sequence 2 — Schedule        check_calendar ─► propose_time ─► what comes back?
                                     confirms ─► book_meeting (invite) ─► update_crm
                                     counter-proposes ─► check_calendar near their time ─► propose_time
                                     goes silent (window) ─► hand off to the Growth Lead

The model decides, the code does. On every reply the model reads the state object and the email and asks for
ONE tool (tools.py describes each). `gate` checks the request against the state — book only a time that was
proposed or just checked free, propose only times check_calendar returned, never past the round cap — and
only then the tool node runs it, under the retry table. The result folds back in and the model chooses again,
until it says done or hands off. Every node reads the state object first and writes it back after; it is saved
on the conversation, so a step that failed is resumed alone next time.
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.agent import calendar, google_calendar, state as agent_state, zoho
from app.agent.inbox import InboundEmail, Inbox, InboxError, reply_token
from app.agent.tools import PROMPT_VERSION, Decision, decide_failure, decide_prompt, system_prompt
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.models import Company, DraftFeedback, Meeting, OutreachDraft, OutreachSend, OutreachThread, ThreadEvent
from app.models.enums import MeetingStatus, PipelineStage, ThreadEventKind as K, ThreadStage as T
from app.outreach.sender import Attachment, EmailSender, carrier
from app.qualification.llm import LLMError, LLMProvider

logger = logging.getLogger("app.agent")
AGENT = "Reply agent"
WAITING = (T.AWAITING_REPLY.value, T.TIMES_OFFERED.value)  # a follow-up window is running
LISTENING = WAITING + (T.BOOKED.value,)  # a reply is acted on (a booked meeting can still be moved)
ACTIVE = LISTENING  # conversations the Growth Lead can take over
_tick_lock = threading.Lock()  # the poller and "Check replies now" never work the inbox at the same time


def _now() -> datetime:
    return datetime.now(UTC)


def new_token() -> str:
    return secrets.token_hex(6)


def reply_address(token: str, settings: Settings | None = None) -> str | None:
    s = settings or get_settings()
    domain = (s.agent_reply_domain or "").strip().lower()
    return f"r-{token}@{domain}" if domain else None


def _event(db: Session, t: OutreachThread, kind: K, summary: str, *, details: dict | None = None,
           inbound_email_id: str | None = None, actor: str = AGENT) -> None:
    db.add(ThreadEvent(thread_id=t.id, kind=kind.value, summary=summary, details=details or {},
                       inbound_email_id=inbound_email_id, actor=actor))


def _verbatim(quote: str, body: str) -> str | None:
    norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()  # noqa: E731
    q = (quote or "").strip()
    return q if q and norm(q) in norm(body) else None


def _first_name(t: OutreachThread) -> str:
    return (t.prospect_name or "there").split()[0]


def _slot_dicts(slots: list[calendar.Slot]) -> list[dict]:
    return [{"start": x.start.isoformat(), "minutes": x.minutes, "text": calendar.label(x.start, x.minutes)}
            for x in slots]


def _day_only(value: str | None) -> date | None:
    """The day, when the prospect named one without a time (midnight is how a model may write that)."""
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(T00:00(:00)?)?", (value or "").strip())
    at = _parse_local(m[1]) if m else None
    return at.astimezone(calendar.tz()).date() if at else None


def _parse_local(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=calendar.tz())).astimezone(UTC)


# ============================================================================ CRM and hand-off


def _crm_stage(t: OutreachThread, st: dict) -> PipelineStage:
    """The CRM stage follows from the state object; the model never picks it."""
    if t.stage == T.HANDED_OFF.value:
        return PipelineStage.NEEDS_FOLLOW_UP
    if st["meeting_status"] == "confirmed":
        return PipelineStage.MEETING_BOOKED
    if st["reply_status"] == "not_interested":
        return PipelineStage.NOT_INTERESTED
    if st["reply_status"] in ("interested", "counter_proposed"):
        return PipelineStage.INTERESTED
    return PipelineStage.NO_REPLY if t.stage == T.NO_REPLY.value else PipelineStage.CONTACTED


def _set_stage(c: Company, t: OutreachThread, stage: PipelineStage, note: str) -> None:
    """The company's pipeline stage, and the same on the conversation for the Zoho copy (zoho.sync)."""
    now = _now()
    c.pipeline_stage, c.pipeline_note, c.pipeline_updated_at = stage.value, note, now
    t.crm_stage, t.crm_note, t.crm_changed_at, t.zoho_attempts = stage.value, note, now, 0


def update_crm(db: Session, t: OutreachThread, stage: PipelineStage, note: str) -> None:
    """Write the outcome back to the CRM (the company's pipeline stage) and log it."""
    c = db.get(Company, t.company_id)
    before = c.pipeline_stage
    _set_stage(c, t, stage, note)
    _event(db, t, K.CRM_UPDATED, f"CRM: {c.name} → {stage.value.replace('_', ' ')}",
           details={"company_id": str(c.id), "from": before, "to": stage.value, "note": note})


def hand_off(db: Session, t: OutreachThread, reason: str, *, kind: K = K.HANDED_OFF, st: dict | None = None) -> None:
    """`st` is the live state object when a turn is running, so what this turn learned is kept."""
    t.stage, t.waiting_until, t.outcome_note = T.HANDED_OFF.value, None, reason
    _event(db, t, kind, f"Handed off to the Growth Lead: {reason}", details={"reason": reason})
    update_crm(db, t, PipelineStage.NEEDS_FOLLOW_UP, reason)
    st = agent_state.load(t.state) if st is None else st
    st["crm_logged"], st["pending"] = True, None
    t.state = dict(st)


def _end(db: Session, t: OutreachThread, stage: T, crm: PipelineStage, reason: str) -> None:
    t.stage, t.waiting_until, t.outcome_note = stage.value, None, reason
    _event(db, t, K.ENDED, reason)
    update_crm(db, t, crm, reason)
    st = agent_state.load(t.state)
    st["crm_logged"] = True
    t.state = st


# ============================================================================ Sequence 1: Start → send_email


def start_thread(db: Session, draft: OutreachDraft, send: OutreachSend, token: str) -> OutreachThread:
    """Called right after the approved cold email went out. A later send of the same draft replaces the
    earlier conversation (review rounds re-send the same draft)."""
    s = get_settings()
    for old in db.scalars(select(OutreachThread).where(OutreachThread.draft_id == draft.id,
                                                       OutreachThread.stage.in_(LISTENING))):
        old.stage, old.waiting_until = T.SUPERSEDED.value, None
        old.outcome_note = "Replaced by a later send of the same draft."
        _event(db, old, K.ENDED, "Replaced by a later send of the same draft.")
    t = OutreachThread(
        draft_id=draft.id, send_id=send.id, company_id=draft.company_id, contact_id=draft.contact_id,
        prospect_name=draft.recipient_name, prospect_email=send.to_email.strip().lower(), reply_token=token,
        reply_to=reply_address(token, s), subject=send.subject, sequence=1, stage=T.AWAITING_REPLY.value,
        state=agent_state.initial(), waiting_until=_now() + timedelta(hours=s.agent_reply_window_hours),
        is_test=send.is_test)
    db.add(t)
    db.flush()
    _event(db, t, K.EMAIL_OUT, f"Cold email sent to {t.prospect_email}",
           details={"tool": "send_email", "subject": send.subject, "body": send.body, "reply_to": t.reply_to,
                    "send_id": str(send.id), "waiting_until": t.waiting_until.isoformat()})
    if not t.reply_to:
        _event(db, t, K.ERROR, "No Reply-To was set (AGENT_REPLY_DOMAIN is empty), so replies may not reach the "
                               "agent. Replies from this address are still matched if they arrive.")
    _set_stage(db.get(Company, t.company_id), t, PipelineStage.CONTACTED, f"Cold email sent to {t.prospect_name}.")
    return t


# ============================================================================ one turn of the agent


class Turn(TypedDict, total=False):
    st: dict  # the state object (working copy; saved on the conversation at the end)
    steps: int  # model decisions this turn
    results: list[dict]  # tool results this turn, as the model sees them
    decision: dict | None  # the tool request being handled
    route: str  # where gate or a tool sends the turn next


@dataclass
class Ctx:
    db: Session
    t: OutreachThread
    provider_factory: Callable[[], LLMProvider]
    sender_factory: Callable[[], EmailSender]
    now: datetime
    email: InboundEmail | None
    acted: bool = False  # an email went out this turn (cannot be undone)
    recorded: bool = False  # the inbound email is stored
    calendar_factory: Callable[[], google_calendar.GoogleCalendar | None] | None = None
    _provider: LLMProvider | None = None
    _sender: EmailSender | None = None
    _google: google_calendar.GoogleCalendar | None = None
    _google_loaded: bool = False
    _busy: list[calendar.Span] | None = None

    @property
    def google(self) -> google_calendar.GoogleCalendar | None:
        if not self._google_loaded:
            self._google = self.calendar_factory() if self.calendar_factory else None
            self._google_loaded = True
        return self._google

    def current(self) -> calendar.Span | None:
        """The time of the meeting this conversation already has: it must not block its own move."""
        m = self.db.get(Meeting, self.t.meeting_id) if self.t.meeting_id else None
        return (m.current_start, m.current_start + timedelta(minutes=m.duration_minutes)) if m else None

    def busy(self) -> list[calendar.Span]:
        """What is on Google Calendar (nothing when it is not connected), read once per turn."""
        if self.google is None:
            return []
        if self._busy is None:
            try:
                found = self.google.busy(self.now, self.now + timedelta(days=calendar.BOOKABLE_DAYS + 1))
            except google_calendar.CalendarError as exc:
                raise ToolFailed(f"no_calendar_access: {exc.message}", transient=exc.transient) from exc
            self._busy = google_calendar.without(found, self.current())
        return self._busy

    @property
    def provider(self) -> LLMProvider:
        self._provider = self._provider or self.provider_factory()
        return self._provider

    @property
    def sender(self) -> EmailSender:
        self._sender = self._sender or self.sender_factory()
        return self._sender


class ToolFailed(Exception):
    def __init__(self, message: str, *, transient: bool):
        super().__init__(message)
        self.message, self.transient = message, transient


def _send(ctx: Ctx, *, body: str, what: str, attachments: list[Attachment] | None = None,
          subject: str | None = None) -> None:
    t, s = ctx.t, get_settings()
    if s.outreach_send_mode == "test_only" and t.prospect_email not in {
            e.lower() for e in s.outreach_test_recipient_list}:
        raise ToolFailed(f"Sending is in test-only mode and {t.prospect_email} is not one of your test "
                         "addresses.", transient=False)
    subj = subject or (t.subject if t.subject.lower().startswith("re:") else f"Re: {t.subject}")
    headers = {"In-Reply-To": t.last_message_id, "References": t.last_message_id} if t.last_message_id else None
    r = ctx.sender.send(to_email=t.prospect_email, to_name=t.prospect_name, subject=subj, body=body,
                        reply_to=t.reply_to, headers=headers, attachments=attachments)
    if not r.ok:
        raise ToolFailed(r.error or "The email was not sent.", transient=r.transient)
    ctx.acted = True
    _event(ctx.db, t, K.EMAIL_OUT, f"Sent the {what} to {t.prospect_email}",
           details={"subject": subj, "body": body, "provider": carrier(ctx.sender, t.prospect_email).provider, "message_id": r.message_id,
                    "attachments": [a.filename for a in attachments or []]})


def _next_by_rule(st: dict, d: dict, tool: str, out: dict) -> tuple[str, dict | None]:
    """Where the turn goes after a tool ran. When the rules leave one possible step it is taken at once, through the
    same gate as the model's choices; the model is asked again only when there is something to judge."""
    status = st["reply_status"]
    if tool == "check_calendar" and status in ("interested", "counter_proposed", "mixed", "needs_info"):
        if out["status"] == "free":
            if status in ("interested", "counter_proposed"):
                return "gate", {**d, "tool": "book_meeting"}
        elif out.get("free_slots"):
            return "gate", {**d, "tool": "propose_time"}
    elif (tool == "propose_time" or tool == "book_meeting" and out["status"] == "booked"
          or tool == "answer" and status in ("needs_info", "mixed")):
        return "finish", None  # the prospect has the next move; finishing also logs the CRM
    elif tool == "book_meeting" and out["status"] == "busy":
        # Refused by the calendar: find the nearest other times (they are then offered). The model could ask for the
        # same time again, which for a move would cancel and rebook the meeting a second time.
        return "gate", {**d, "tool": "check_calendar", "date_time": None, "shift_minutes": None, "label": None}
    return "decide", None


def _emailed(results: list[dict], tool: str) -> bool:
    """Did this tool already reach the prospect this turn? A booking that found the time taken did not."""
    done = _last(results, tool)
    if tool == "book_meeting":
        return bool(done) and done["result"].get("status") == "booked"
    return tool in ("propose_time", "answer") and done is not None


def _last(results: list[dict], tool: str) -> dict | None:
    return next((r for r in reversed(results) if r.get("tool") == tool and "result" in r), None)


# ---------------------------------------------------------------------------- the tools' code


def tool_check_calendar(ctx: Ctx, st: dict, d: dict) -> dict:
    s = get_settings()
    avoid = set(st["times_rejected"])
    at = _parse_local(d.get("date_time"))
    if d.get("date_time") and at is None:
        raise ToolFailed(f"'{d['date_time']}' is not a date and time.", transient=False)
    day = _day_only(d.get("date_time"))
    try:
        if day is not None:  # a day but no time: offer times on it, never book one they did not choose
            slots = calendar.check_calendar(ctx.db, now=ctx.now, day=day, avoid=avoid, exclude_thread_id=ctx.t.id,
                                            exclude_meeting_id=ctx.t.meeting_id, external=ctx.busy())
            st["requested_time"] = None
            out = {"date_time": f"{day:%a} {day.day} {day:%b}", "status": "slots" if slots else "no_free_slots",
                   "free_slots": _slot_dicts(slots)}
        elif at is not None:  # check_calendar(date): is that exact time free?
            status, why = calendar.check_time(ctx.db, at, now=ctx.now, exclude_thread_id=ctx.t.id,
                                              exclude_meeting_id=ctx.t.meeting_id, external=ctx.busy())
            st["requested_time"] = at.isoformat()
            minutes = s.calendar_meeting_minutes
            free = [calendar.Slot(at, minutes)] if status == "free" else calendar.check_calendar(
                ctx.db, now=ctx.now, near=at, avoid=avoid, exclude_thread_id=ctx.t.id,
                exclude_meeting_id=ctx.t.meeting_id, external=ctx.busy())
            out = {"date_time": calendar.label(at, minutes), "status": status, "why": why,
                   "free_slots": _slot_dicts(free)}
        else:  # the next free slots, near what they asked for if they countered with a time
            near = _parse_local(st["requested_time"]) if st["reply_status"] == "counter_proposed" else None
            slots = calendar.check_calendar(ctx.db, now=ctx.now, near=near, avoid=avoid,
                                            exclude_thread_id=ctx.t.id, exclude_meeting_id=ctx.t.meeting_id,
                                            external=ctx.busy())
            out = {"status": "slots" if slots else "no_free_slots", "free_slots": _slot_dicts(slots)}
    except SQLAlchemyError as exc:
        raise ToolFailed("no_calendar_access: the calendar could not be read.", transient=True) from exc
    st["calendar_checked"] = True
    return out


def tool_propose_time(ctx: Ctx, st: dict, results: list[dict], answer: str | None = None) -> dict:
    s = get_settings()
    answer = (answer or "").strip()
    if len(answer) > 800 or _not_in_facts(answer):
        answer = ""  # the times still go out; the question is covered on the call
    checked = _last(results, "check_calendar")
    slots = (checked or {}).get("result", {}).get("free_slots", [])[: s.calendar_slots_offered]
    offered = [{"label": chr(65 + i), **x} for i, x in enumerate(slots)]
    ask = f"Would {'any of these' if len(offered) > 1 else 'this'} work for a {s.calendar_meeting_minutes}-minute call?"
    lines = "\n".join(f"  {o['label']})  {o['text']}" for o in offered)
    if answer:
        intro = f"{answer}\n\n{ask}"
    elif st["reply_round"] or st["meeting_status"] == "confirmed":
        intro = f"No problem at all, happy to work around your schedule. Here are my closest free slots. {ask}"
    else:
        intro = f"Thanks for getting back to us. {ask}"
    zone = f"{ctx.now.astimezone(calendar.tz()):%Z}"
    body = (f"Hi {_first_name(ctx.t)},\n\n{intro}\n\n{lines}\n\nJust reply with the letter that suits you best.\n\n"
            f"If you'd prefer another time, I'm free on {calendar.hours_text()} ({zone}). Feel free to tell me what works "
            f"for you; I'm open to hearing from you as well.\n\nBest,\n{s.outreach_sender_name}")
    _send(ctx, body=body, what="times email")
    st["times_proposed"] = offered
    if st["meeting_status"] != "confirmed":  # moving a booked meeting keeps it booked until the new time is agreed
        st["meeting_status"] = "pending_confirmation"
    t = ctx.t
    t.sequence = 2
    if t.stage != T.BOOKED.value:
        t.stage = T.TIMES_OFFERED.value
        t.waiting_until = ctx.now + timedelta(hours=s.agent_slot_window_hours)
    return {"status": "sent", "times": [f"{o['label']}: {o['text']}" for o in offered]}


_NOT_IN_FACTS = re.compile(r"https?://|www\.|[$€£₹]\s?\d|\b\d+(\.\d+)?\s?(%|percent|usd|inr|dollars|rupees)", re.I)
# Seen live: "Pricing depends on your company's size". The agent has no pricing facts, so any claim is invented.
_PRICE_CLAIM = re.compile(r"\b(pric\w+|costs?|fees?)\b[^.?!]*\b(depend\w*|based on|starts?|starting|var(y|ies)|tailored|"
                          r"custom\w*|affordable|cheap\w*|lower|competitive|flexible|per (user|month|year))\b", re.I)


# Seen in a test: "A lot of teams we work with moved over from Vanta". It knows no customers, so that is invented too.
_CUSTOMER_CLAIM = re.compile(
    r"\b(teams|companies|customers|clients|businesses|people|startups)\b[^.?!]{0,40}\b(we work with|we've (worked|helped)|we "
    r"have (worked|helped)|tell us|told us|love us|(moved|switched|migrated|came|come)( over)? (from|to))\b|"
    r"\b(our|other|many|most|several) (customers|clients)\b|\bI(?:'ve| have) (seen|helped|worked with)\b", re.I)


def _not_in_facts(text: str) -> bool:
    text = text.replace("\u2019", "'")
    return bool(_NOT_IN_FACTS.search(text) or _PRICE_CLAIM.search(text) or _CUSTOMER_CLAIM.search(text))


def tool_answer(ctx: Ctx, st: dict, text: str) -> dict:
    s, t = get_settings(), ctx.t
    _send(ctx, body=f"Hi {_first_name(t)},\n\n{text.strip()}\n\nBest,\n{s.outreach_sender_name}", what="answer")
    st["answers_sent"] += 1
    if t.stage in WAITING:  # they have the next move again
        hours = s.agent_reply_window_hours if t.stage == T.AWAITING_REPLY.value else s.agent_slot_window_hours
        t.waiting_until = ctx.now + timedelta(hours=hours)
    return {"status": "sent"}


def tool_book_meeting(ctx: Ctx, st: dict, slot: dict) -> dict:
    s, t, db = get_settings(), ctx.t, ctx.db
    start = datetime.fromisoformat(slot["start"])
    if not calendar.is_free(db, start, slot["minutes"], exclude_thread_id=t.id, exclude_meeting_id=t.meeting_id):
        st["times_rejected"] = sorted(set(st["times_rejected"]) | {slot["start"]})
        return {"status": "busy", "why": "the time was just taken"}
    company = db.get(Company, t.company_id)
    existing = db.get(Meeting, t.meeting_id) if t.meeting_id else None
    title = existing.title if existing else f"{s.calendar_meeting_title} ({company.name})"
    description = f"{s.calendar_meeting_title} between {s.outreach_sender_name} and {t.prospect_name}."
    when = calendar.spoken(start)
    good_news = (f"No problem at all, I've moved our call to {when}." if existing else f"Great, you're booked for {when}.")
    subject = f"{"New time" if existing else "You're booked"}: {when}"
    closing = (f"If anything changes, just reply here and we'll find another time.\n\nLooking forward to speaking with "
               f"you.\n\nBest,\n{s.outreach_sender_name}")

    event = st.get("calendar_event")
    ours = existing is not None and not event and "invite_sequence" in st  # our own invite is moved by our own invite
    b = None
    if ctx.google is not None and not ours:
        try:  # repeating it after a timeout finds the same event instead of booking twice
            b = ctx.google.book(
                event_id=event or uuid.uuid5(t.id, "meeting").hex, start=start, minutes=slot["minutes"], title=title,
                description=description, name=t.prospect_name, email=t.prospect_email, timezone=s.calendar_timezone,
                moving=ctx.current() if event else None)
        except google_calendar.SlotTaken as exc:
            st["times_rejected"] = sorted(set(st["times_rejected"]) | {slot["start"]})
            return {"status": "busy", "why": exc.message}
        except google_calendar.CalendarError as exc:
            if exc.transient:
                raise ToolFailed(exc.message, transient=True) from exc
            by_hand = " Remove the event at the old time from Google Calendar." if event else ""
            _event(db, t, K.ERROR, f"{exc.message} Sending our own calendar invite instead.{by_hand}")

    if b is not None:  # it is on Google Calendar, and Google emails the invite with the Meet link
        ctx.acted = True
        st.update(calendar_event=b.event_id, join_link=b.join_url or st.get("join_link"))
        meeting_id = existing.id if existing else uuid.uuid4()
        join = f"\n\nJoin link: {st['join_link']}" if st.get("join_link") else ""
        body = (f"Hi {_first_name(t)},\n\n{good_news} {'An updated' if existing else 'A'} Google Calendar invite is on "
                f"its way.{join}\n\n{closing}")
        try:  # the invite already went out from Google; a failed confirmation must not undo the booking
            _send(ctx, body=body, what="booking confirmation", subject=subject)
        except ToolFailed as exc:
            _event(db, t, K.ERROR, f"Booking confirmation email not sent ({exc.message}); Google already sent the "
                                   "invite.")
        invite = "google"
    else:  # Google is not connected, or refused: our own .ics invite
        meeting_id = existing.id if existing else uuid.uuid4()
        sequence = st.get("invite_sequence", -1) + 1
        ics = calendar.ics_invite(
            uid=f"{meeting_id}@sprinto-ai", start=start, minutes=slot["minutes"], title=title, sequence=sequence,
            description=description, organizer_name=s.outreach_sender_name,
            organizer_email=getattr(ctx.sender, "from_email", "") or "", attendee_name=t.prospect_name,
            attendee_email=t.prospect_email)
        body = (f"Hi {_first_name(t)},\n\n{good_news} The {'updated ' if existing else ''}calendar invite is attached; "
                f"just accept it.\n\n{closing}")
        # The invite is the irreversible part: send it first, then write the booking it announced.
        _send(ctx, body=body, what="updated calendar invite" if existing else "calendar invite", subject=subject, attachments=[
            Attachment("invite.ics", ics.encode(), "text/calendar; method=REQUEST")])
        st["invite_sequence"] = sequence
        invite = "ics"
        st.update(calendar_event=None, join_link=None)

    notes = f"Booked by the reply agent from {t.prospect_email}'s reply." + (
        f" Join: {st['join_link']}" if st.get("join_link") else "")
    if existing:
        existing.current_start, existing.duration_minutes = start, slot["minutes"]
    else:
        db.add(Meeting(id=meeting_id, company_id=t.company_id, contact_id=t.contact_id, person_name=t.prospect_name,
                       person_email=t.prospect_email, title=title, original_start=start, current_start=start,
                       duration_minutes=slot["minutes"], status=MeetingStatus.SCHEDULED.value, booked_by=AGENT,
                       notes=notes))
        db.flush()
    t.meeting_id, t.stage, t.waiting_until, t.sequence = meeting_id, T.BOOKED.value, None, 2
    t.outcome_note = f"Meeting {'moved to' if existing else 'booked for'} {slot['text']}."
    st.update(meeting_status="confirmed", crm_logged=False, requested_time=None)
    return {"status": "booked", "meeting_id": str(meeting_id), "time": slot["text"], "moved": bool(existing),
            "invite": invite, "join_link": st.get("join_link")}


def tool_update_crm(ctx: Ctx, st: dict, note: str | None) -> dict:
    stage = _crm_stage(ctx.t, st)
    try:
        with ctx.db.begin_nested():
            update_crm(ctx.db, ctx.t, stage, note or ctx.t.outcome_note or stage.value.replace("_", " "))
    except SQLAlchemyError as exc:
        raise ToolFailed("The CRM could not be updated.", transient=False) from exc
    st["crm_logged"] = True
    return {"status": "logged", "stage": stage.value}


def _bookable(st: dict, d: dict, results: list[dict]) -> dict | None:
    """The slot a book_meeting request may book: a proposed time by label, or a time check_calendar reported
    free in this turn. Anything else is refused."""
    if d.get("label"):
        return next((o for o in st["times_proposed"] if o["label"] == d["label"].strip().upper()), None)
    at = _parse_local(d.get("date_time"))
    if at is None:
        return None
    for r in results:
        res = r.get("result") or {}
        if r.get("tool") == "check_calendar" and res.get("status") == "free":
            slot = res["free_slots"][0]
            if datetime.fromisoformat(slot["start"]) == at:
                return slot
    return None


def _record_inbound(ctx: Ctx, st: dict, d: Decision) -> None:
    """The first decision on a new email: store the email and fold what it means into the state object."""
    e, t = ctx.email, ctx.t
    _event(ctx.db, t, K.EMAIL_IN, f"Reply from {e.sender}", inbound_email_id=e.id,
           details={"subject": e.subject, "body": e.body, "received_at": e.received_at.isoformat(),
                    "message_id": e.message_id})
    if e.message_id:
        t.last_message_id = e.message_id
    before = st["reply_status"]
    st["calendar_checked"] = False  # a new request: what was checked before no longer answers it
    if d.reply_status == "counter_proposed" and st["times_proposed"]:
        st["times_rejected"] = sorted(set(st["times_rejected"]) | {o["start"] for o in st["times_proposed"]})
        st["reply_round"] += 1
    if d.reply_status != "unclear" or before == "no_reply":
        st["reply_status"] = d.reply_status
    if st["reply_status"] != before:
        st["crm_logged"] = False
    ctx.recorded = True


# ---------------------------------------------------------------------------- the graph


TOOL_NODES = ("check_calendar", "propose_time", "book_meeting", "answer", "update_crm")
EVENT_KIND = {"check_calendar": K.CALENDAR_CHECKED, "book_meeting": K.MEETING_BOOKED}


def build_graph(ctx: Ctx):
    s = get_settings()
    db, t = ctx.db, ctx.t

    def node_start(turn: Turn) -> Turn:
        st = turn["st"]
        if st["pending"]:  # resume: only the step that failed runs again
            p = st["pending"]
            _event(db, t, K.CLASSIFIED, f"Retrying {p['tool'].replace('_', ' ')} "
                   f"(attempt {st['failures'].get(p['tool'], 0) + 1})",
                   details={"tool": p["tool"], "args": p.get("args", {}), "resumed": True})
            return {"decision": {"tool": p["tool"], **p.get("args", {}), "resumed": True}}
        return {"decision": None}

    def node_decide(turn: Turn) -> Turn:
        st, steps = turn["st"], turn.get("steps", 0)
        if steps >= s.agent_max_steps:
            return {"decision": {"tool": "hand_off", "reason": f"No outcome after {steps} steps."}}
        meeting = db.get(Meeting, t.meeting_id) if t.meeting_id else None
        email = {"from": ctx.email.sender, "subject": ctx.email.subject, "body": ctx.email.body} if ctx.email else None
        first = db.get(OutreachSend, t.send_id)
        prompt = decide_prompt(
            our_email={"subject": first.subject, "body": first.body[:2000]} if first else None,
            state=st, email=email, tool_results=turn.get("results", []), timezone=s.calendar_timezone,
            now_local=ctx.now.astimezone(calendar.tz()).strftime("%A %Y-%m-%d %H:%M"),
            meeting={"time": calendar.label(meeting.current_start, meeting.duration_minutes),
                     "date_time": meeting.current_start.astimezone(calendar.tz()).strftime("%Y-%m-%dT%H:%M")}
            if meeting else None)
        try:
            res = ctx.provider.generate_json(system=system_prompt(), prompt=prompt, schema=Decision)
            d = Decision.model_validate_json(res.text)
        except (LLMError, ValidationError) as exc:
            if not ctx.acted:
                raise  # nothing happened yet: leave the email unread, it is read again next time
            msg = getattr(exc, "public_message", None) or "Gemini's answer was not usable."
            _event(db, t, K.ERROR, f"Stopped after an AI error: {msg}")
            return {"decision": {"tool": "done"}, "steps": steps + 1}
        if not ctx.recorded and ctx.email:
            _record_inbound(ctx, st, d)
        _event(db, t, K.CLASSIFIED, f"Decided: {d.tool.replace('_', ' ')}" + (f" — {d.reason}" if d.reason else ""),
               details={"reply_status": d.reply_status, "tool": d.tool, "date_time": d.date_time, "label": d.label,
                        "quote": _verbatim(d.quote, ctx.email.body if ctx.email else ""), "reason": d.reason,
                        "model": res.model, "prompt_version": PROMPT_VERSION})
        return {"decision": d.model_dump(), "steps": steps + 1}

    def node_gate(turn: Turn) -> Turn:
        st, d, results = turn["st"], dict(turn["decision"]), list(turn.get("results", []))
        tool = d["tool"]
        if d.get("resumed") or tool == "hand_off":
            return {"route": tool}
        if tool == "done":
            return {"route": "finish"}
        if _emailed(results, tool):
            # Asked for again in the same turn: the prospect already has that email. End the turn; a refusal would go
            # back to the model, which could simply ask once more.
            return {"decision": {"tool": "done"}, "route": "finish"}
        refusal = None
        booked = db.get(Meeting, t.meeting_id) if t.meeting_id else None
        if tool in ("check_calendar", "book_meeting") and d.get("shift_minutes") and booked is not None:
            # "15 minutes later" is worked out here: models are unreliable at clock arithmetic.
            d["date_time"], d["label"] = (booked.current_start + timedelta(minutes=d["shift_minutes"])).isoformat(), None
        if tool in ("check_calendar", "propose_time", "book_meeting") and st["reply_status"] == "not_interested":
            refusal = "the prospect is not interested"
        elif tool == "answer":
            text = (d.get("answer") or "").strip()
            if st["answers_sent"] >= s.agent_max_answers:
                return {"decision": {"tool": "hand_off", "reason": f"Still asking after {st['answers_sent']} answers."},
                        "route": "hand_off"}
            if not text or len(text) > 1500:
                refusal = "write the answer's text in `answer`, 2–5 sentences"
            elif st["reply_status"] == "not_interested":
                refusal = "the prospect is not interested"
            elif _not_in_facts(text):
                refusal = ("no prices, percentages or links, nothing about what the price depends on (say only that you "
                           "will cover it on the call), and nothing about Sprinto's customers or their results")
        elif tool == "propose_time":
            checked = _last(results, "check_calendar")
            if not checked or not checked["result"].get("free_slots"):
                refusal = "run check_calendar first; only times it returned can be proposed"
            elif st["reply_round"] >= s.agent_max_slot_rounds:
                return {"decision": {"tool": "hand_off", "reason": f"Still no agreed time after "
                                     f"{st['reply_round']} rounds of times."}, "route": "hand_off"}
        elif tool == "book_meeting":
            slot = _bookable(st, d, results)
            if slot is None:
                refusal = ("book only one of times_proposed (by label) or a date_time check_calendar just "
                           "reported free")
            else:
                return {"decision": {**d, "slot": slot}, "route": "book_meeting"}
        if refusal:
            results.append({"tool": tool, "args": {k: d.get(k) for k in ("date_time", "label")},
                            "refused": refusal})
            _event(db, t, K.ERROR, f"Refused {tool.replace('_', ' ')}: {refusal}", details={"decision": d})
            return {"results": results, "route": "decide"}
        return {"decision": d, "route": tool}

    def tool_node(tool: str) -> Callable[[Turn], Turn]:
        def node(turn: Turn) -> Turn:
            st, d = turn["st"], turn["decision"]
            results = list(turn.get("results", []))
            before = agent_state.load(st)
            args = {k: d[k] for k in ("date_time", "label", "slot", "note", "answer") if d.get(k) is not None}
            try:
                if tool == "check_calendar":
                    out = tool_check_calendar(ctx, st, d)
                elif tool == "propose_time":
                    if d.get("resumed"):  # the times the failed send was going to offer
                        results.append({"tool": "check_calendar", "result": {"free_slots": d["slots"]}})
                    out = tool_propose_time(ctx, st, results, d.get("answer"))
                elif tool == "book_meeting":
                    out = tool_book_meeting(ctx, st, d["slot"])
                elif tool == "answer":
                    out = tool_answer(ctx, st, d["answer"])
                else:
                    out = tool_update_crm(ctx, st, d.get("note"))
            except ToolFailed as exc:
                if tool == "propose_time":
                    checked = _last(results, "check_calendar")
                    args["slots"] = (checked or {}).get("result", {}).get("free_slots", [])
                return _failed(turn, tool, args, exc, results)
            st["failures"][tool], st["pending"] = 0, None
            results.append({"tool": tool, "args": {k: v for k, v in args.items() if k != "slot"}, "result": out})
            if tool in EVENT_KIND:
                summary = (f"check_calendar({out.get('date_time', 'next free slots')}) → {out['status']}"
                           if tool == "check_calendar" else
                           f"{'Moved to' if out.get('moved') else 'Booked'} {out['time']}" if out["status"] == "booked"
                           else f"book_meeting → {out['status']}: {out.get('why')}")
                _event(db, t, EVENT_KIND[tool], summary,
                       details={"args": args, "result": out, "state_changes": agent_state.changed(before, st)})
            if not ctx.email:
                return {"results": results, "route": "finish"}
            route, decision = _next_by_rule(st, d, tool, out)
            return {"results": results, "route": route, **({"decision": decision} if decision else {})}
        return node

    def _failed(turn: Turn, tool: str, args: dict, exc: ToolFailed, results: list[dict]) -> Turn:
        st = turn["st"]
        so_far = st["failures"].get(tool, 0)
        action = decide_failure(tool, transient=exc.transient, failures_so_far=so_far)
        _event(db, t, K.ERROR, f"{tool} failed ({'transient' if exc.transient else 'permanent'}): {exc.message} "
                               f"→ {action}",
               details={"tool": tool, "error": exc.message, "transient": exc.transient, "action": action,
                        "failures": so_far + 1})
        if action == "retry":  # remember it and end the turn; next time only this step runs
            st["failures"][tool] = so_far + 1
            st["pending"] = {"tool": tool, "args": args}
            return {"route": "finish"}
        st["failures"][tool], st["pending"] = 0, None
        if action == "skip":
            results.append({"tool": tool, "args": args, "failed": exc.message, "skipped": True})
            return {"results": results, "route": "decide" if ctx.email else "finish"}
        reason = f"{tool.replace('_', ' ')} failed: {exc.message}"
        hand_off(db, t, reason, kind=K.ERROR if action == "abort" else K.HANDED_OFF, st=st)
        if action == "abort":
            t.outcome_note = f"Aborted — {reason}"
        return {"route": END}

    def node_hand_off(turn: Turn) -> Turn:
        hand_off(db, t, (turn["decision"] or {}).get("reason") or "The reply needs a person.",
                 st=turn["st"])
        return {}

    def node_finish(turn: Turn) -> Turn:
        st = turn["st"]
        if t.stage == T.HANDED_OFF.value or st["pending"]:
            return {}
        if st["reply_status"] in ("unclear", "needs_info", "mixed") and not ctx.acted:
            hand_off(db, t, "The reply needs a person: its intent is unclear." if st["reply_status"] == "unclear" else
                     f"{t.prospect_name} has a question the agent did not answer.", st=st)
            return {}
        if st["reply_status"] == "not_interested" and t.stage in WAITING:
            t.stage, t.waiting_until = T.NOT_INTERESTED.value, None
            t.outcome_note = t.outcome_note or f"{t.prospect_name} is not interested."
            _event(db, t, K.ENDED, t.outcome_note)
        elif st["reply_status"] in ("interested", "counter_proposed") and t.stage == T.AWAITING_REPLY.value:
            hand_off(db, t, "The prospect is interested but no times were offered.", st=st)
            return {}
        if not st["crm_logged"] and st["reply_status"] != "no_reply":
            try:  # the outcome must reach the CRM even if the model never asked for update_crm
                tool_update_crm(ctx, st, None)
            except ToolFailed as exc:  # retry table: escalate immediately, a person logs it
                hand_off(db, t, f"update crm failed: {exc.message} Log the outcome by hand.", st=st)
        return {}

    def writes_state(fn: Callable[[Turn], Turn]) -> Callable[[Turn], Turn]:
        """Every node reads the state object before acting and writes it back after."""
        def node(turn: Turn) -> Turn:
            return {**fn(turn), "st": turn["st"]}
        return node

    g = StateGraph(Turn)
    g.add_node("start", writes_state(node_start))
    g.add_node("decide", writes_state(node_decide))
    g.add_node("gate", writes_state(node_gate))
    for name in TOOL_NODES:
        g.add_node(name, writes_state(tool_node(name)))
    g.add_node("hand_off", writes_state(node_hand_off))
    g.add_node("finish", writes_state(node_finish))
    g.add_edge(START, "start")
    g.add_conditional_edges("start", lambda turn: "gate" if turn.get("decision") else
                            ("decide" if ctx.email else "finish"), ["gate", "decide", "finish"])
    g.add_edge("decide", "gate")
    g.add_conditional_edges("gate", lambda turn: turn["route"], [*TOOL_NODES, "hand_off", "decide", "finish"])
    for name in TOOL_NODES:
        g.add_conditional_edges(name, lambda turn: turn["route"], ["decide", "gate", "finish", END])
    g.add_edge("hand_off", END)
    g.add_edge("finish", END)
    return g.compile()


def run_turn(db: Session, t: OutreachThread, *, email: InboundEmail | None, provider_factory, sender_factory,
             now: datetime, calendar_factory=None) -> None:
    """One turn: a new reply (email) or a resumed step (email None). Saves the state object at the end.
    Raises LLMError/ValidationError if the model failed before anything happened."""
    ctx = Ctx(db=db, t=t, provider_factory=provider_factory, sender_factory=sender_factory, now=now, email=email,
              calendar_factory=calendar_factory)
    final = build_graph(ctx).invoke({"st": agent_state.load(t.state), "steps": 0, "results": []},
                                    {"recursion_limit": 60})
    st = final["st"]
    if st["reply_status"] in ("interested", "counter_proposed"):
        t.sequence = 2
    t.state = dict(st)  # a new object, so SQLAlchemy sees the JSONB change


# ============================================================================ the tick


@dataclass
class TickResult:
    emails_seen: int = 0
    replies_processed: int = 0
    reviews: int = 0  # answers to draft previews
    unmatched: int = 0
    timed_out: int = 0
    resumed: int = 0
    crm_synced: int = 0  # stage changes copied to Zoho
    errors: list[str] = field(default_factory=list)


def _match(db: Session, email: InboundEmail) -> OutreachThread | None:
    token = reply_token(email.to, get_settings().agent_reply_domain)
    if token:
        t = db.scalar(select(OutreachThread).where(OutreachThread.reply_token == token))
        if t is not None:
            return t
    # Fallback: the prospect wrote to another address we receive at. Their live conversation; when several share the
    # address (one inbox standing in for three companies), only the one with this subject. Never a guess.
    live = db.scalars(select(OutreachThread).where(OutreachThread.prospect_email == email.sender,
                                                   OutreachThread.stage.in_(LISTENING))
                      .order_by(OutreachThread.created_at.desc())).all()
    if len(live) <= 1:
        return live[0] if live else None
    topic = lambda x: re.sub(r"^((re|fwd?|aw)\s*:\s*)+", "", x.strip(), flags=re.I).lower()  # noqa: E731
    sent = lambda t: db.scalars(select(ThreadEvent.details).where(ThreadEvent.thread_id == t.id,  # noqa: E731
                                                                    ThreadEvent.kind == K.EMAIL_OUT.value))
    same = [t for t in live if topic(email.subject) in {topic(t.subject), *(topic(d.get("subject") or "") for d in sent(t) if d)}]
    return same[0] if len(same) == 1 else None


def sweep(db: Session, *, now: datetime) -> int:
    """Follow-up windows: no reply in Sequence 1 ends it; silence in Sequence 2 hands it to the Growth Lead."""
    n = 0
    for t in db.scalars(select(OutreachThread).where(OutreachThread.stage.in_(WAITING),
                                                     OutreachThread.waiting_until < now).with_for_update()):
        _event(db, t, K.TIMED_OUT, "Follow-up window passed with no reply",
               details={"waiting_until": t.waiting_until.isoformat()})
        if t.stage == T.AWAITING_REPLY.value:
            _end(db, t, T.NO_REPLY, PipelineStage.NO_REPLY, f"No reply from {t.prospect_name}.")
        else:
            hand_off(db, t, f"{t.prospect_name} went silent after being offered times.")
        n += 1
    db.commit()
    return n


def _guarded(out: TickResult, db: Session, who: str, fn: Callable[[], None]) -> bool:
    """Run one turn and commit it. A model failure before any action rolls back (read again next time)."""
    try:
        fn()
        db.commit()
        return True
    except (LLMError, ValidationError) as exc:
        db.rollback()
        msg = getattr(exc, "public_message", None) or "Gemini's answer was not usable."
        out.errors.append(f"{who}: {msg} The reply will be read again next time.")
    except IntegrityError:
        db.rollback()  # processed by a concurrent run
    except AppError as exc:  # Gemini or sending not configured: nothing is half-done; stop this tick
        db.rollback()
        out.errors.append(exc.message)
        raise
    return False


def tick(session_factory: sessionmaker, *, inbox: Inbox | None, provider_factory: Callable[[], LLMProvider],
         sender_factory: Callable[[], EmailSender], now: datetime | None = None,
         calendar_factory: Callable[[], google_calendar.GoogleCalendar | None] | None = None,
         zoho_factory: Callable[[], zoho.ZohoClient | None] | None = None) -> TickResult:
    """Resume failed steps, read new replies and act on each, apply the follow-up windows, then copy the CRM
    changes to Zoho."""
    from app.services import draft_review  # it uses this module's reply addresses

    out = TickResult()
    with _tick_lock:
        now = now or _now()
        try:
            with session_factory() as db:  # 1. resume: only the step that failed runs again
                ids = db.scalars(select(OutreachThread.id).where(
                    OutreachThread.stage.in_(LISTENING),
                    OutreachThread.state["pending"].as_string().is_not(None))).all()
                for tid in ids:
                    t = db.scalar(select(OutreachThread).where(OutreachThread.id == tid).with_for_update())
                    if agent_state.load(t.state)["pending"] and _guarded(out, db, t.prospect_name, lambda t=t: run_turn(
                            db, t, email=None, provider_factory=provider_factory, sender_factory=sender_factory,
                            now=now, calendar_factory=calendar_factory)):
                        out.resumed += 1
            if inbox is not None:  # 2. new replies, oldest first
                try:
                    recent = inbox.recent()
                except InboxError as exc:
                    out.errors.append(exc.message)
                    recent = []
                out.emails_seen = len(recent)
                for meta in sorted(recent, key=lambda e: e.received_at):
                    with session_factory() as db:
                        if db.scalar(select(ThreadEvent.id).where(ThreadEvent.inbound_email_id == meta.id)):
                            continue
                        preview = draft_review.preview_for(db, reply_token(meta.to, get_settings().agent_reply_domain))
                        if preview is not None:  # the Growth Lead answered a draft preview
                            if meta.received_at < preview.created_at or db.scalar(select(DraftFeedback.id).where(
                                    DraftFeedback.inbound_email_id == meta.id)):
                                continue
                            try:
                                email = inbox.fetch(meta)
                            except InboxError as exc:
                                out.errors.append(exc.message)
                                continue
                            if _guarded(out, db, "Draft review", lambda db=db, p=preview, email=email:
                                        draft_review.on_reply(db, p, email, provider_factory=provider_factory,
                                                              sender_factory=sender_factory)):
                                out.reviews += 1
                            continue
                        t = _match(db, meta)
                        if t is None or meta.received_at < t.created_at:
                            out.unmatched += 1
                            continue
                        t = db.scalar(select(OutreachThread).where(OutreachThread.id == t.id).with_for_update())
                        if t.stage in LISTENING and agent_state.load(t.state)["pending"]:
                            continue  # the step that failed finishes first; this reply is read next time
                        try:
                            email = inbox.fetch(meta)
                        except InboxError as exc:
                            out.errors.append(exc.message)
                            continue
                        if t.stage not in LISTENING:
                            _event(db, t, K.EMAIL_IN, f"Reply from {email.sender} after the conversation ended "
                                   f"({t.stage.replace('_', ' ')}); left for the Growth Lead",
                                   inbound_email_id=email.id, details={"subject": email.subject, "body": email.body})
                            db.commit()
                            out.replies_processed += 1
                            continue
                        if _guarded(out, db, t.prospect_name, lambda db=db, t=t, email=email: run_turn(
                                db, t, email=email, provider_factory=provider_factory,
                                sender_factory=sender_factory, now=now, calendar_factory=calendar_factory)):
                            out.replies_processed += 1
        except AppError:
            pass  # already in out.errors; the follow-up windows still apply
        with session_factory() as db:  # 3. follow-up windows
            out.timed_out = sweep(db, now=now)
        client = zoho_factory() if zoho_factory else None
        if client is not None:  # 4. the Zoho copy, after everything the agent does is saved
            out.crm_synced, errors = zoho.sync(session_factory, client)
            out.errors += errors
    return out


# ============================================================================ background poller


class Poller:
    """Runs `tick` every AGENT_POLL_SECONDS in a daemon thread (off when 0).

    After a tick with errors it waits longer (5 s, 10 s, … up to 60 s): a reply that failed stays unread, so a short
    interval would otherwise send it to the AI again every second. The first clean tick returns to normal."""

    BACKOFF_S, BACKOFF_MAX_S = 5, 60

    def __init__(self, fn: Callable[[], object], seconds: int):
        self._fn, self._seconds = fn, seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="reply-agent", daemon=True)

    def start(self) -> Poller:
        if self._seconds > 0:
            self._thread.start()
        return self

    def _run(self) -> None:
        failures = 0
        while not self._stop.wait(self.wait_after(failures)):
            try:
                result = self._fn()
                failures = failures + 1 if getattr(result, "errors", None) else 0
            except Exception:  # noqa: BLE001 — one bad tick must not stop the poller
                failures += 1
                logger.exception("Reply agent tick failed")

    def wait_after(self, failures: int) -> int:
        if not failures:
            return self._seconds
        return max(self._seconds, min(self.BACKOFF_S * 2 ** min(failures - 1, 5), self.BACKOFF_MAX_S))

    def stop(self) -> None:
        self._stop.set()


def default_tick(session_factory: sessionmaker) -> Callable[[], TickResult | None]:
    from app.agent.inbox import InboxNotConfiguredError, build_inbox
    from app.outreach.sender import build_sender
    from app.qualification.llm import build_provider

    def run() -> TickResult | None:
        try:
            inbox = build_inbox()
        except InboxNotConfiguredError:
            inbox = None  # still resume steps and apply the follow-up windows
        return tick(session_factory, inbox=inbox, provider_factory=build_provider, sender_factory=build_sender,
                    calendar_factory=google_calendar.build_google_calendar, zoho_factory=zoho.build_zoho)
    return run
