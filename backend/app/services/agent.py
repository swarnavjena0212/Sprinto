"""Reply agent service: the conversation list and detail, "Check replies now", take over, calendar preview."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.agent import calendar, engine, state as agent_state
from app.agent.google_calendar import google_configured
from app.agent.zoho import sync_status, zoho_configured
from app.agent.tools import RETRY_TABLE, TOOLS
from app.agent.inbox import Inbox, InboxNotConfiguredError
from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError
from app.models import Company, Meeting, OutreachThread, ThreadEvent
from app.outreach.sender import EmailSender
from app.qualification.llm import LLMProvider
from app.schemas.agent import (
    AgentConfig,
    CalendarOut,
    CheckRepliesResult,
    ThreadDetail,
    ThreadEventOut,
    ThreadItem,
    ThreadsOut,
)


class ConversationClosedError(ConflictError):
    code = "conversation_closed"


def config() -> AgentConfig:
    s = get_settings()
    ok = s.agent_reply_configured
    return AgentConfig(
        replies_configured=ok, reply_domain=(s.agent_reply_domain or None),
        setup=None if ok else ("Set AGENT_REPLY_DOMAIN in backend/.env to your Resend receiving domain (Resend → "
                               "Emails → Receiving → the three dots → Receiving address), keep RESEND_API_KEY set, "
                               "and restart the backend."),
        ai_configured=bool((s.gemini_api_key or "").strip()), poll_seconds=s.agent_poll_seconds,
        reply_window_hours=s.agent_reply_window_hours, slot_window_hours=s.agent_slot_window_hours,
        max_slot_rounds=s.agent_max_slot_rounds,
        calendar={"timezone": s.calendar_timezone, "hours": f"{s.calendar_day_start}–{s.calendar_day_end}",
                  "workdays": s.calendar_workdays, "meeting_minutes": s.calendar_meeting_minutes,
                  "source": "google" if google_configured(s) else "app"},
        crm="zoho" if zoho_configured(s) else "app")


def _item(db: Session, t: OutreachThread, company: Company, last: str | None) -> dict:
    meeting = db.get(Meeting, t.meeting_id) if t.meeting_id else None
    return {"id": t.id, "draft_id": t.draft_id, "company_id": t.company_id, "company_name": company.name,
            "pipeline_stage": company.pipeline_stage, "prospect_name": t.prospect_name,
            "prospect_email": t.prospect_email, "sequence": t.sequence, "stage": t.stage,
            "slot_rounds": agent_state.load(t.state)["reply_round"], "waiting_until": t.waiting_until, "meeting_id": t.meeting_id,
            "meeting_start": meeting.current_start if meeting else None, "outcome_note": t.outcome_note,
            "zoho_status": sync_status(t) if zoho_configured() else None, "zoho_error": t.zoho_error,
            "is_test": t.is_test, "last_event": last, "created_at": t.created_at, "updated_at": t.updated_at}


def list_threads(db: Session, *, stage: str | None = None) -> ThreadsOut:
    q = select(OutreachThread).order_by(OutreachThread.updated_at.desc())
    if stage:
        q = q.where(OutreachThread.stage == stage)
    threads = db.scalars(q.limit(200)).all()
    companies = {c.id: c for c in db.scalars(select(Company).where(
        Company.id.in_({t.company_id for t in threads})))} if threads else {}
    last = {}
    if threads:
        for e in db.scalars(select(ThreadEvent).where(ThreadEvent.thread_id.in_([t.id for t in threads]))
                            .order_by(ThreadEvent.seq)):
            last[e.thread_id] = e.summary
    counts = dict(db.execute(select(OutreachThread.stage, func.count()).group_by(OutreachThread.stage)).all())
    return ThreadsOut(items=[_item(db, t, companies[t.company_id], last.get(t.id)) for t in threads],
                      counts=counts, config=config())


def detail(db: Session, thread_id: uuid.UUID) -> ThreadDetail:
    t = db.get(OutreachThread, thread_id)
    if t is None:
        raise NotFoundError("Conversation not found.")
    events = db.scalars(select(ThreadEvent).where(ThreadEvent.thread_id == t.id).order_by(ThreadEvent.seq)).all()
    return ThreadDetail(**_item(db, t, db.get(Company, t.company_id), events[-1].summary if events else None),
                        subject=t.subject, reply_to=t.reply_to,
                        offered_slots=agent_state.load(t.state)["times_proposed"],
                        state=agent_state.load(t.state), tools=tool_cards(),
                        events=[ThreadEventOut.model_validate(e) for e in events])


def check_replies(db: Session, session_factory: sessionmaker, *, inbox_factory: Callable[[], Inbox],
                  provider_factory: Callable[[], LLMProvider],
                  sender_factory: Callable[[], EmailSender],
                  calendar_factory: Callable[[], object] | None = None,
                  zoho_factory: Callable[[], object] | None = None) -> CheckRepliesResult:
    """Run the agent once now. Without a receiving domain the inbox is skipped, but follow-up windows still
    apply; the reason is returned in `errors`."""
    errors: list[str] = []
    try:
        inbox = inbox_factory()
    except InboxNotConfiguredError as exc:
        inbox, errors = None, [exc.message]
    r = engine.tick(session_factory, inbox=inbox, provider_factory=provider_factory, sender_factory=sender_factory,
                    calendar_factory=calendar_factory, zoho_factory=zoho_factory)
    db.expire_all()
    return CheckRepliesResult(emails_seen=r.emails_seen, replies_processed=r.replies_processed,
                              unmatched=r.unmatched, timed_out=r.timed_out, errors=errors + r.errors,
                              threads=list_threads(db))


def take_over(db: Session, thread_id: uuid.UUID, *, actor: str, reason: str) -> ThreadDetail:
    t = db.scalar(select(OutreachThread).where(OutreachThread.id == thread_id).with_for_update())
    if t is None:
        raise NotFoundError("Conversation not found.")
    if t.stage not in engine.ACTIVE:
        db.rollback()
        raise ConversationClosedError(f"This conversation already ended ({t.stage.replace('_', ' ')}).",
                                      details={"stage": t.stage})
    engine.hand_off(db, t, f"Taken over by {actor}: {reason}")
    db.commit()
    return detail(db, thread_id)


def tool_cards() -> list[dict]:
    """What the model is told about each tool, and the retry table row for it."""
    out = []
    for name, desc in TOOLS.items():
        p = RETRY_TABLE.get(name)
        out.append({"name": name, "description": desc,
                    "retry": None if p is None else {"retries": p.retries, "on_transient": p.on_transient,
                                                     "on_permanent": p.on_permanent, "why": p.why}})
    return out


def calendar_preview(db: Session) -> CalendarOut:
    s = get_settings()
    slots = calendar.check_calendar(db, now=datetime.now(UTC), count=6)
    return CalendarOut(timezone=s.calendar_timezone, working_hours=f"{s.calendar_day_start}–{s.calendar_day_end}",
                       workdays=s.calendar_workdays, meeting_minutes=s.calendar_meeting_minutes,
                       next_free=[{"label": chr(65 + i), "start": x.start, "minutes": x.minutes,
                                   "text": calendar.label(x.start, x.minutes)} for i, x in enumerate(slots)])
