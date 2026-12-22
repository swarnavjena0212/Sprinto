"""Meetings: book, list, read clients' replies (Resend receiving inbox), and accept or ignore a requested time change.

The time first booked (`original_start`) never changes. A change found in an email is stored as a pending
request and applied to `current_start` only when the Growth Lead accepts it."""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.meetings.extract import SYSTEM, DelayRequest, build_prompt
from app.meetings.mailbox import SETUP, Mailbox, MailboxError, mailbox_configured
from app.models import Company, Contact, Meeting, MeetingReschedule
from app.models.enums import MeetingStatus, RescheduleStatus
from app.qualification.llm import LLMError, LLMProvider
from app.schemas.meetings import CheckRepliesOut, MeetingIn, MeetingOut, MeetingsOut, RescheduleOut

logger = logging.getLogger(__name__)
R = RescheduleStatus


class ContactHasNoEmailError(ConflictError):
    code = "contact_has_no_email"


class AlreadyDecidedError(ConflictError):
    code = "already_decided"


def _now() -> datetime:
    return datetime.now(UTC)


def _out(db: Session, m: Meeting) -> MeetingOut:
    company = db.get(Company, m.company_id) if m.company_id else None
    requests = db.scalars(select(MeetingReschedule).where(MeetingReschedule.meeting_id == m.id)
                          .order_by(MeetingReschedule.email_received_at.desc())).all()
    return MeetingOut(
        id=m.id, company_id=m.company_id, company_name=company.name if company else None, contact_id=m.contact_id,
        person_name=m.person_name, person_email=m.person_email, person_title=m.person_title, title=m.title,
        original_start=m.original_start, current_start=m.current_start,
        rescheduled=m.current_start != m.original_start, duration_minutes=m.duration_minutes, status=m.status,
        booked_by=m.booked_by, notes=m.notes, replies_checked_at=m.replies_checked_at,
        requests=[RescheduleOut.model_validate(r) for r in requests], created_at=m.created_at)


def list_meetings(db: Session) -> MeetingsOut:
    settings = get_settings()
    ok = mailbox_configured(settings)
    meetings = db.scalars(select(Meeting).order_by(Meeting.current_start)).all()
    return MeetingsOut(
        items=[_out(db, m) for m in meetings], replies_configured=ok,
        ai_configured=bool((settings.gemini_api_key or "").strip()),
        replies_setup=None if ok else SETUP)


def book(db: Session, data: MeetingIn) -> MeetingOut:
    company_id, name, email, title = data.company_id, data.person_name, data.person_email, data.person_title
    if data.contact_id is not None:
        contact = db.get(Contact, data.contact_id)
        if contact is None:
            raise NotFoundError("Contact not found.")
        if not contact.email:
            raise ContactHasNoEmailError(f"{contact.full_name} has no email address yet, so replies cannot be "
                                         "matched. Find their email first, or enter the person by hand.")
        company_id, name, email, title = contact.company_id, contact.full_name, contact.email, contact.job_title
    if company_id is not None and db.get(Company, company_id) is None:
        raise NotFoundError("Company not found.")
    start = data.start.astimezone(UTC)
    m = Meeting(company_id=company_id, contact_id=data.contact_id, person_name=name.strip(),
                person_email=email.strip().lower(), person_title=title, title=data.title.strip(),
                original_start=start, current_start=start, duration_minutes=data.duration_minutes,
                status=MeetingStatus.SCHEDULED.value, booked_by=data.booked_by, notes=data.notes)
    db.add(m)
    db.commit()
    return _out(db, m)


def _verbatim(quote: str, body: str) -> str | None:
    """Keep Gemini's quote only if it really is in the email (whitespace-insensitive)."""
    norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()  # noqa: E731
    q = quote.strip()
    return q if q and norm(q) in norm(body) else None


def check_replies(db: Session, *, mailbox_factory: Callable[[], Mailbox],
                  provider_factory: Callable[[], LLMProvider], meeting_id: uuid.UUID | None = None) -> CheckRepliesOut:
    """Read each upcoming meeting's person's new emails and record any request to move the meeting."""
    stmt = select(Meeting).where(Meeting.status == MeetingStatus.SCHEDULED.value)
    if meeting_id is not None:
        if db.get(Meeting, meeting_id) is None:
            raise NotFoundError("Meeting not found.")
        stmt = stmt.where(Meeting.id == meeting_id)
    else:
        # Meetings the reply agent booked are watched by the agent (Conversations); reading them here too would
        # answer the same email twice.
        stmt = stmt.where(Meeting.current_start >= _now() - timedelta(days=1), Meeting.booked_by != "Reply agent")
    meetings = db.scalars(stmt.order_by(Meeting.current_start)).all()
    mailbox = mailbox_factory()  # 503 when the Resend receiving inbox is not configured
    provider = provider_factory()  # 503 when Gemini is not configured
    limit = get_settings().meetings_max_messages
    read = new = 0
    errors: list[str] = []
    for m in meetings:
        try:
            messages = mailbox.messages_from(m.person_email, after=m.created_at, limit=limit)
        except MailboxError as exc:
            errors.append(exc.message)
            break  # a sign-in or quota problem affects every meeting
        seen = set(db.scalars(select(MeetingReschedule.gmail_message_id).where(MeetingReschedule.meeting_id == m.id)))
        for msg in sorted(messages, key=lambda x: x.received_at):
            if msg.id in seen or msg.sender != m.person_email.lower():
                continue
            try:
                result = provider.generate_json(
                    system=SYSTEM, schema=DelayRequest,
                    prompt=build_prompt(meeting_title=m.title, scheduled_start=m.current_start, person=m.person_name,
                                        subject=msg.subject, body=msg.body))
                req = DelayRequest.model_validate_json(result.text)
            except LLMError as exc:
                errors.append(f"{m.person_name}: {exc.public_message} The email will be read again next time.")
                continue
            except ValidationError:
                errors.append(f"{m.person_name}: Gemini's answer was not usable. The email will be read again next time.")
                continue
            delay = req.delay_minutes if req.asks_to_move and req.delay_minutes and abs(req.delay_minutes) <= 1440 \
                else None
            explanation = req.explanation.strip() or None
            if req.asks_to_move and delay is None:
                explanation = "Asks to move the meeting, but the amount of time is not clear. " + (explanation or "")
            db.add(MeetingReschedule(
                meeting_id=m.id, gmail_message_id=msg.id, email_from=msg.sender, email_subject=msg.subject,
                email_received_at=msg.received_at, email_excerpt=_verbatim(req.quote, msg.body),
                requested_delay_minutes=delay, time_before=m.current_start,
                proposed_start=m.current_start + timedelta(minutes=delay) if delay else None,
                status=(R.PENDING if delay else R.NO_REQUEST).value, explanation=explanation,
                provider=result.provider, model_name=result.model))
            read += 1
            new += 1 if delay else 0
        m.replies_checked_at = _now()
        db.commit()
    return CheckRepliesOut(meetings_checked=len(meetings), emails_read=read, new_requests=new, errors=errors,
                           meetings=list_meetings(db))


def _decide(db: Session, reschedule_id: uuid.UUID, by: str, accept: bool) -> MeetingOut:
    r = db.scalar(select(MeetingReschedule).where(MeetingReschedule.id == reschedule_id).with_for_update())
    if r is None:
        raise NotFoundError("Request not found.")
    if r.status != R.PENDING.value:
        db.rollback()
        raise AlreadyDecidedError(f"This request is already {r.status.replace('_', ' ')}.",
                                  details={"status": r.status})
    m = db.scalar(select(Meeting).where(Meeting.id == r.meeting_id).with_for_update())
    if accept:
        m.current_start = r.proposed_start
    r.status = (R.ACCEPTED if accept else R.IGNORED).value
    r.decided_by, r.decided_at = by, _now()
    db.commit()
    return _out(db, m)


def accept(db: Session, reschedule_id: uuid.UUID, by: str) -> MeetingOut:
    return _decide(db, reschedule_id, by, True)


def ignore(db: Session, reschedule_id: uuid.UUID, by: str) -> MeetingOut:
    return _decide(db, reschedule_id, by, False)


__all__ = ["AppError", "accept", "book", "check_replies", "ignore", "list_meetings"]
