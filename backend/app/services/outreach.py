"""Outreach review (Part 8): drafting runs, the review queue, edits, scoring, approval and sending.

Rules enforced here (and backed by the database where possible):
* the AI original is never modified; every human edit is a new version;
* every score is stored with its method version and weights;
* nothing is sent unless a person approved a specific version and confirmed the send;
* a draft is delivered at most once.
"""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Callable

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.models import (
    Company,
    Contact,
    DisagreementScore,
    EmailQualityScore,
    HumanDecision,
    OutreachDraft,
    OutreachDraftVersion,
    OutreachEvent,
    OutreachSend,
    OutreachLearning,
    WorkflowExecution,
)
from app.models.enums import (
    DecisionType,
    EmailVerificationStatus,
    OutreachEventType,
    OutreachStatus,
    QualificationStatus,
    QualityScoreStatus,
    SendStatus,
)
from app.outreach import diff, scoring
from app.outreach.generate import WORKFLOW_NAME, run_outreach_drafting
from app.outreach.markers import TEST_PROVIDER
from app.outreach.prompt import PROMPT_VERSION
from app.outreach.sections import RULES_VERSION
from app.outreach import insights as insights_mod
from app.outreach import quality
from app.outreach import learning
from app.agent import engine as agent
from app.outreach.sender import EmailSender, carrier, from_address, sending_status
from app.qualification.llm import LLMProvider
from app.schemas.outreach import (
    CompareOut,
    CurrentContent,
    DraftDetailOut,
    InsightsOut,
    DraftLoopOut,
    LearningsOut,
    QualityScoreOut,
    ReviewRounds,
    DraftQueueItem,
    EligibleItem,
    EventOut,
    MethodologyOut,
    OriginalDraft,
    OutreachConfigOut,
    OutreachRunOut,
    OverviewOut,
    QueueOut,
    Recipient,
    ScoreOut,
    SendingConfig,
    SendOut,
    VersionOut,
)
from app.services import ai_runs
from app.services import contacts as contact_service

S = OutreachStatus
ACTIONS: dict[str, list[str]] = {
    S.AWAITING_REVIEW: ["start_review", "edit", "approve", "reject"],
    S.IN_REVIEW: ["edit", "approve", "reject"],
    S.EDITED: ["edit", "approve", "reject"],
    S.READY_TO_SEND: ["send", "edit", "reject"],
    S.FAILED: ["send", "edit", "reject"],
    S.SENT: [],
    S.REJECTED: ["reopen"],
}


class QualificationRequiredError(ConflictError):
    code = "qualification_required"


class ContactSelectionRequiredError(ConflictError):
    code = "contact_selection_required"


class InvalidTransitionError(ConflictError):
    code = "invalid_transition"


class StaleVersionError(ConflictError):
    code = "stale_version"


class NoChangesError(AppError):
    status_code = 422
    code = "no_changes"


class SendBlockedError(ConflictError):
    code = "send_blocked"


class ReviewLimitError(ConflictError):
    code = "review_limit_reached"


class NoEditsError(ConflictError):
    code = "no_edits"


def now() -> datetime:
    return datetime.now(UTC)


# ============================================================================ drafting


def selected_contact(db: Session, company_id: uuid.UUID):
    """The decision-maker a reviewer approved or selected (Part 7), or None. The ranking's own pick is not
    enough: an email goes only to a person a human chose."""
    rec = contact_service.recommendation(db, company_id)
    if rec.recommended_by != "reviewer" or rec.recommended_contact is None:
        return None
    return rec.recommended_contact


def start_drafting(db: Session, company_id: uuid.UUID, *, runner, provider_factory: Callable[[], LLMProvider],
                   contact_id: uuid.UUID | None, requested_by: str, hunter_factory=None,
                   instructions: str | None = None) -> OutreachRunOut:
    company = ai_runs.lock_company(db, company_id)
    status = contact_service.effective_icp_status(db, company.id)
    if status != QualificationStatus.QUALIFIED.value:
        db.rollback()
        raise QualificationRequiredError(
            "Email drafts are written for ICP-qualified companies only. " + (
                "This company has no ICP assessment yet." if status is None else
                f"Its current ICP status is '{status.replace('_', ' ')}'."), details={"icp_status": status})
    chosen = selected_contact(db, company.id)
    if chosen is None:
        db.rollback()
        raise ContactSelectionRequiredError(
            "Approve or select a decision-maker in Contact Intelligence first; drafts are written only to a "
            "person a reviewer chose.")
    if contact_id is not None and contact_id != chosen.contact_id:
        db.rollback()
        raise ContactSelectionRequiredError(
            f"That contact is not the selected decision-maker ({chosen.full_name}). Select them first.")
    provider = provider_factory()  # raises 503 when Gemini is not configured; nothing is created
    ex = ai_runs.create_run(db, company.id, WORKFLOW_NAME, "Email drafting")
    cid = chosen.contact_id

    def job():
        run_outreach_drafting(ex.id, company.id, cid, session_factory=runner.session_factory, provider=provider,
                              actor=requested_by, hunter_factory=hunter_factory,
                              instructions=(instructions or "").strip() or None)

    runner.submit(job)
    db.expire_all()
    return run_out(db.get(WorkflowExecution, ex.id))


def run_out(ex: WorkflowExecution) -> OutreachRunOut:
    draft_id = (ex.details or {}).get("draft_id")
    return OutreachRunOut(id=ex.id, company_id=ex.company_id, workflow_name=ex.workflow_name, status=ex.status,
                          created_at=ex.created_at, started_at=ex.started_at, completed_at=ex.completed_at,
                          error_details=ex.error_details, details=ex.details or {},
                          result_id=uuid.UUID(draft_id) if draft_id else None)


def latest_run(db: Session, company_id: uuid.UUID) -> OutreachRunOut | None:
    ex = ai_runs.latest_run(db, company_id, WORKFLOW_NAME)
    return run_out(ex) if ex else None


# ============================================================================ read


def _versions(db: Session, draft_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[OutreachDraftVersion]]:
    out: dict[uuid.UUID, list[OutreachDraftVersion]] = {}
    if draft_ids:
        for v in db.scalars(select(OutreachDraftVersion).where(OutreachDraftVersion.draft_id.in_(draft_ids))
                            .order_by(OutreachDraftVersion.version_number)):
            out.setdefault(v.draft_id, []).append(v)
    return out


def _scores(db: Session, draft_ids: list[uuid.UUID]) -> dict[uuid.UUID, DisagreementScore]:
    """Latest score per version (a version could be re-scored by a future method; the newest is shown)."""
    out: dict[uuid.UUID, DisagreementScore] = {}
    if draft_ids:
        for s in db.scalars(select(DisagreementScore).where(DisagreementScore.draft_id.in_(draft_ids))
                            .order_by(DisagreementScore.computed_at)):
            out[s.version_id] = s
    return out


def _shown_version(d: OutreachDraft, versions: list[OutreachDraftVersion]) -> OutreachDraftVersion | None:
    """The approved version once approved; otherwise the latest edit."""
    if d.status in (S.READY_TO_SEND, S.SENT, S.FAILED):
        return next((v for v in versions if v.id == d.approved_version_id), None)
    return versions[-1] if versions else None


def _queue_item(d: OutreachDraft, company: Company, versions, scores) -> DraftQueueItem:
    shown = _shown_version(d, versions)
    sc = scores.get(shown.id) if shown else None
    return DraftQueueItem(
        id=d.id, company_id=d.company_id, company_name=company.name, domain=company.domain, contact_id=d.contact_id,
        contact_name=d.recipient_name, contact_title=d.recipient_title, recipient_email=d.recipient_email,
        recipient_email_status=d.recipient_email_status, subject=shown.subject if shown else d.original_subject,
        created_at=d.created_at, updated_at=d.updated_at, status=d.status, versions=len(versions),
        disagreement_score=sc.score if sc else None, disagreement_level=sc.level if sc else None,
        actions=ACTIONS[d.status])


def queue(db: Session, *, status: OutreachStatus | None = None, q: str | None = None,
          company_id: uuid.UUID | None = None) -> QueueOut:
    stmt = select(OutreachDraft, Company).join(Company, Company.id == OutreachDraft.company_id)
    if company_id:
        stmt = stmt.where(OutreachDraft.company_id == company_id)
    rows = db.execute(stmt.order_by(OutreachDraft.created_at.desc())).all()
    counts = Counter(d.status for d, _c in rows)
    if q and q.strip():
        needle = q.strip().lower()
        rows = [(d, c) for d, c in rows if needle in c.name.lower() or needle in c.domain.lower()
                or needle in d.recipient_name.lower() or needle in (d.recipient_email or "").lower()
                or needle in (d.recipient_title or "").lower()]
    if status:
        rows = [(d, c) for d, c in rows if d.status == status.value]
    ids = [d.id for d, _c in rows]
    versions, scores = _versions(db, ids), _scores(db, ids)
    items = [_queue_item(d, c, versions.get(d.id, []), scores) for d, c in rows]
    return QueueOut(items=items, total=len(items), counts={s.value: counts.get(s.value, 0) for s in S})


def _draft(db: Session, draft_id: uuid.UUID, *, lock: bool = False) -> OutreachDraft:
    stmt = select(OutreachDraft).where(OutreachDraft.id == draft_id)
    d = db.scalar(stmt.with_for_update() if lock else stmt)
    if d is None:
        raise NotFoundError("Draft not found.")
    return d


def _score_out(s: DisagreementScore | None) -> ScoreOut | None:
    return ScoreOut.model_validate(s) if s else None


def detail(db: Session, draft_id: uuid.UUID) -> DraftDetailOut:
    d = _draft(db, draft_id)
    company = db.get(Company, d.company_id)
    contact = db.get(Contact, d.contact_id)
    versions = _versions(db, [d.id]).get(d.id, [])
    scores = _scores(db, [d.id])
    sends = db.scalars(select(OutreachSend).where(OutreachSend.draft_id == d.id)
                       .order_by(OutreachSend.attempted_at)).all()
    events = db.scalars(select(OutreachEvent).where(OutreachEvent.draft_id == d.id)
                        .order_by(OutreachEvent.seq)).all()
    latest = versions[-1] if versions else None
    current = CurrentContent(version_id=latest.id if latest else None,
                             version_number=latest.version_number if latest else 0,
                             subject=latest.subject if latest else d.original_subject,
                             body=latest.body if latest else d.original_body)
    approved_number = None
    if d.status in (S.READY_TO_SEND, S.SENT, S.FAILED):
        approved_number = next((v.version_number for v in versions if v.id == d.approved_version_id), 0)
    return DraftDetailOut(
        id=d.id, company_id=d.company_id, company_name=company.name, domain=company.domain,
        recipient=Recipient(contact_id=d.contact_id, name=d.recipient_name, title=d.recipient_title,
                            email=d.recipient_email, email_status=d.recipient_email_status,
                            current_email=contact.email if contact and contact.email != d.recipient_email else None),
        original=OriginalDraft(subject=d.original_subject, body=d.original_body, generated_at=d.generated_at,
                               provider=d.provider, model_name=d.model_name, prompt_version=d.prompt_version,
                               instructions=d.instructions),
        generation_details=d.generation_details or {}, status=d.status, current=current,
        versions=[VersionOut(id=v.id, version_number=v.version_number, subject=v.subject, body=v.body,
                             edited_by=v.edited_by, note=v.note, created_at=v.created_at,
                             score=_score_out(scores.get(v.id))) for v in versions],
        latest_score=_score_out(scores.get(latest.id)) if latest else None,
        approved_version_id=d.approved_version_id, approved_version_number=approved_number,
        approved_at=d.approved_at, approved_by=d.approved_by,
        sends=[SendOut.model_validate(s) for s in sends],
        quality_scores=[QualityScoreOut.model_validate(q) for q in db.scalars(
            select(EmailQualityScore).where(EmailQualityScore.draft_id == d.id)
            .order_by(EmailQualityScore.created_at))],
        events=[EventOut.model_validate(e) for e in events],
        actions=ACTIONS[d.status], sending=sending_config(),
        review_rounds=ReviewRounds(
            used=db.scalar(select(func.count()).select_from(OutreachSend).where(
                OutreachSend.draft_id == d.id, OutreachSend.status == SendStatus.SENT.value,
                OutreachSend.is_test.is_(True))) or 0,
            max=get_settings().outreach_max_review_rounds),
        created_at=d.created_at, updated_at=d.updated_at)


def sending_config() -> SendingConfig:
    settings = get_settings()
    ok, reason = sending_status(settings)
    provider = ("resend" if (settings.resend_api_key or "").strip() else "smtp") if ok else None
    return SendingConfig(configured=ok, reason=reason, from_email=from_address(settings) if ok else None,
                         provider=provider, mode=settings.outreach_send_mode,
                         test_recipients=settings.outreach_test_recipient_list)


# ============================================================================ review actions


def _require(d: OutreachDraft, action: str) -> None:
    if action not in ACTIONS[d.status]:
        raise InvalidTransitionError(
            f"Cannot {action.replace('_', ' ')} a draft that is '{d.status.replace('_', ' ')}'.",
            details={"status": d.status, "allowed": ACTIONS[d.status]})


def _event(db: Session, d: OutreachDraft, event_type: OutreachEventType, actor: str, *, to: str | None = None,
           version_id=None, send_id=None, comment=None, details=None) -> None:
    db.add(OutreachEvent(draft_id=d.id, event_type=event_type.value, actor=actor, from_status=d.status if to else None,
                         to_status=to, version_id=version_id, send_id=send_id, comment=comment,
                         details=details or {}))
    if to:
        d.status = to


def start_review(db: Session, draft_id: uuid.UUID, actor: str) -> DraftDetailOut:
    d = _draft(db, draft_id, lock=True)
    if d.status == S.AWAITING_REVIEW:
        _event(db, d, OutreachEventType.REVIEW_STARTED, actor, to=S.IN_REVIEW.value)
        db.commit()
    else:
        db.rollback()  # already under review or further along: nothing to record
    return detail(db, draft_id)


def save_version(db: Session, draft_id: uuid.UUID, *, subject: str, body: str, edited_by: str, note: str | None,
                 base_version_id: uuid.UUID | None) -> DraftDetailOut:
    d = _draft(db, draft_id, lock=True)
    _require(d, "edit")
    versions = _versions(db, [d.id]).get(d.id, [])
    latest = versions[-1] if versions else None
    if base_version_id != (latest.id if latest else None):
        db.rollback()
        raise StaleVersionError("This draft was edited since you opened it. Reload to see the latest version.",
                                details={"latest_version_id": str(latest.id) if latest else None})
    subject, body = subject.strip(), body.strip()
    if not subject or not body:
        db.rollback()
        raise NoChangesError("Subject and body cannot be empty.")
    cur_subject = latest.subject if latest else d.original_subject
    cur_body = latest.body if latest else d.original_body
    if subject == cur_subject and body == cur_body:
        db.rollback()
        raise NoChangesError("Nothing changed since the last saved version.")
    v = OutreachDraftVersion(draft_id=d.id, version_number=(latest.version_number + 1) if latest else 1,
                             subject=subject, body=body, edited_by=edited_by, note=note)
    db.add(v)
    db.flush()
    result = scoring.score(d.original_subject, d.original_body, subject, body, get_settings().outreach_weights)
    sc = DisagreementScore(draft_id=d.id, version_id=v.id, score=result.score, level=result.level["key"],
                           methodology_version=result.methodology_version, weights=result.weights,
                           breakdown=result.breakdown)
    db.add(sc)
    db.flush()
    if d.status in (S.READY_TO_SEND, S.FAILED):
        d.approved_version_id = d.approved_at = d.approved_by = None  # an edit withdraws the earlier approval
    _event(db, d, OutreachEventType.EDITED, edited_by, to=S.EDITED.value, version_id=v.id, comment=note,
           details={"version_number": v.version_number, "subject_changed": subject != cur_subject,
                    "body_changed": body != cur_body})
    _event(db, d, OutreachEventType.SCORED, "system", version_id=v.id,
           details={"score": result.score, "level": result.level["key"],
                    "methodology_version": result.methodology_version})
    db.commit()
    return detail(db, draft_id)


def approve(db: Session, draft_id: uuid.UUID, *, version_id: uuid.UUID | None, approved_by: str,
            comment: str | None) -> DraftDetailOut:
    d = _draft(db, draft_id, lock=True)
    _require(d, "approve")
    number = 0
    if version_id is not None:
        v = db.get(OutreachDraftVersion, version_id)
        if v is None or v.draft_id != d.id:
            db.rollback()
            raise NotFoundError("Version not found for this draft.")
        number = v.version_number
    d.approved_version_id, d.approved_at, d.approved_by = version_id, now(), approved_by
    _event(db, d, OutreachEventType.APPROVED, approved_by, to=S.READY_TO_SEND.value, version_id=version_id,
           comment=comment, details={"version_number": number})
    db.commit()
    return detail(db, draft_id)


def reject(db: Session, draft_id: uuid.UUID, *, rejected_by: str, reason: str) -> DraftDetailOut:
    d = _draft(db, draft_id, lock=True)
    _require(d, "reject")
    d.approved_version_id = d.approved_at = d.approved_by = None
    _event(db, d, OutreachEventType.REJECTED, rejected_by, to=S.REJECTED.value, comment=reason)
    learning.record_rejection(db, d, reason)  # feedback loop: a rejection is the strongest signal
    db.commit()
    return detail(db, draft_id)


def reopen(db: Session, draft_id: uuid.UUID, *, actor: str, comment: str | None) -> DraftDetailOut:
    d = _draft(db, draft_id, lock=True)
    _require(d, "reopen")
    has_edits = db.scalar(select(func.count()).select_from(OutreachDraftVersion)
                          .where(OutreachDraftVersion.draft_id == d.id))
    _event(db, d, OutreachEventType.REOPENED, actor, to=(S.EDITED if has_edits else S.IN_REVIEW).value,
           comment=comment)
    db.commit()
    return detail(db, draft_id)


def send(db: Session, draft_id: uuid.UUID, *, version_id: uuid.UUID | None, confirm: bool, sent_by: str,
         sender_factory: Callable[[], EmailSender]) -> DraftDetailOut:
    if not confirm:
        raise SendBlockedError("Sending needs an explicit confirmation (confirm: true).")
    if get_settings().outreach_send_mode == "test_only":
        raise SendBlockedError("Sending is in test-only mode: emails go only to your own test addresses "
                               "(OUTREACH_TEST_RECIPIENTS), never to the company. Use Send test email.",
                               details={"mode": "test_only"})
    d = _draft(db, draft_id, lock=True)
    _require(d, "send")
    if version_id != d.approved_version_id:
        db.rollback()
        raise StaleVersionError("The version you are sending is not the approved one. Reload and approve again.",
                                details={"approved_version_id": str(d.approved_version_id)
                                         if d.approved_version_id else None})
    if not d.recipient_email:
        db.rollback()
        raise SendBlockedError("The recipient has no email address. Find one in Contact Intelligence and "
                               "generate a new draft for them.")
    if d.recipient_email_status == EmailVerificationStatus.INVALID.value:
        db.rollback()
        raise SendBlockedError("The recipient's address was verified as invalid; it will not be sent.")
    sender = sender_factory()  # 503 when SMTP is not configured; nothing is recorded as sent
    v = db.get(OutreachDraftVersion, version_id) if version_id else None
    subject, body = (v.subject, v.body) if v else (d.original_subject, d.original_body)
    _event(db, d, OutreachEventType.SEND_ATTEMPTED, sent_by, version_id=version_id,
           details={"to": d.recipient_email, "provider": carrier(sender, d.recipient_email).provider})
    token = agent.new_token()  # replies come back to r-<token>@AGENT_REPLY_DOMAIN and open this conversation
    result = sender.send(to_email=d.recipient_email, to_name=d.recipient_name, subject=subject, body=body,
                         reply_to=agent.reply_address(token))
    row = OutreachSend(draft_id=d.id, version_id=version_id, to_email=d.recipient_email,
                       from_email=carrier(sender, d.recipient_email).from_email, subject=subject, body=body,
                       status=SendStatus.SENT.value if result.ok else SendStatus.FAILED.value,
                       provider=carrier(sender, d.recipient_email).provider, message_id=result.message_id, error=result.error, sent_by=sent_by)
    db.add(row)
    db.flush()
    if result.ok:
        _event(db, d, OutreachEventType.SENT, sent_by, to=S.SENT.value, version_id=version_id, send_id=row.id,
               details={"message_id": result.message_id})
        _store_quality(db, d, row)
        agent.start_thread(db, d, row, token)
    else:
        _event(db, d, OutreachEventType.SEND_FAILED, sent_by, to=S.FAILED.value, version_id=version_id,
               send_id=row.id, details={"error": result.error})
    try:
        db.commit()
    except IntegrityError as exc:  # the one-sent-per-draft index: a concurrent send already succeeded
        db.rollback()
        raise SendBlockedError("This draft was already sent.") from exc
    return detail(db, draft_id)


class NotATestAddressError(AppError):
    status_code = 422
    code = "not_a_test_address"


def send_test(db: Session, draft_id: uuid.UUID, *, subject: str, body: str, base_version_id: uuid.UUID | None,
              to: str, confirm: bool, sent_by: str, sender_factory: Callable[[], EmailSender]) -> DraftDetailOut:
    """Send the text on screen to one of the team's own test addresses — never to the prospect.

    It is the Growth Lead's decision on this draft: changed text is saved and scored as a new version, that
    version is approved, and the draft is marked sent (once). What was sent gets a quality score (quality-v2)."""
    if not confirm:
        raise SendBlockedError("Sending needs an explicit confirmation (confirm: true).")
    settings = get_settings()
    allowed = {e.lower(): e for e in settings.outreach_test_recipient_list}
    if to.strip().lower() not in allowed:
        raise NotATestAddressError(
            "That address is not one of your test addresses. Add it to OUTREACH_TEST_RECIPIENTS in backend/.env.",
            details={"allowed": list(allowed.values())})
    to_email = allowed[to.strip().lower()]
    d = _draft(db, draft_id)
    if d.status == S.REJECTED:
        raise InvalidTransitionError("This draft was rejected. Reopen it or draft another one.",
                                     details={"status": d.status})
    delivered = db.scalars(select(OutreachSend).where(OutreachSend.draft_id == d.id,
                                                      OutreachSend.status == SendStatus.SENT.value)).all()
    if any(not s.is_test for s in delivered):
        raise InvalidTransitionError("This draft was already sent to the company. Draft another one.",
                                     details={"status": d.status})
    rounds, limit = len(delivered), settings.outreach_max_review_rounds
    if rounds >= limit:
        raise ReviewLimitError(f"This draft has had all {limit} review rounds. Draft another one.",
                               details={"used": rounds, "max": limit})
    sender = sender_factory()  # 503 when sending is not configured; nothing is recorded
    if d.status == S.SENT:
        # A finished review round: open the next one so the text can be edited and sent again.
        d = _draft(db, draft_id, lock=True)
        _event(db, d, OutreachEventType.REOPENED, sent_by, to=S.IN_REVIEW.value,
               comment=f"Review round {rounds + 1} of {limit}", details={"round": rounds + 1})
        db.flush()
    current = _current(db, d)
    if (subject.strip(), body.strip()) != (current.subject, current.body):
        save_version(db, draft_id, subject=subject, body=body, edited_by=sent_by, note="Edited before sending",
                     base_version_id=base_version_id)
        current = _current(db, _draft(db, draft_id))
    elif base_version_id != current.version_id:
        raise StaleVersionError("This draft changed since you opened it. Reload to see the latest version.",
                                details={"latest_version_id": str(current.version_id) if current.version_id
                                         else None})
    d = _draft(db, draft_id, lock=True)
    if d.status != S.READY_TO_SEND or d.approved_version_id != current.version_id:
        if d.status == S.AWAITING_REVIEW:
            _event(db, d, OutreachEventType.REVIEW_STARTED, sent_by, to=S.IN_REVIEW.value)
        d.approved_version_id, d.approved_at, d.approved_by = current.version_id, now(), sent_by
        _event(db, d, OutreachEventType.APPROVED, sent_by, to=S.READY_TO_SEND.value, version_id=current.version_id,
               comment="Approved by sending a test email", details={"version_number": current.version_number})
    _event(db, d, OutreachEventType.SEND_ATTEMPTED, sent_by, version_id=current.version_id,
           details={"to": to_email, "provider": carrier(sender, to_email).provider, "test": True})
    token = agent.new_token()
    result = sender.send(to_email=to_email, to_name=sent_by, subject=current.subject, body=current.body,
                         reply_to=agent.reply_address(token))
    row = OutreachSend(draft_id=d.id, version_id=current.version_id, to_email=to_email,
                       from_email=carrier(sender, to_email).from_email, subject=current.subject, body=current.body,
                       status=SendStatus.SENT.value if result.ok else SendStatus.FAILED.value,
                       provider=carrier(sender, to_email).provider, message_id=result.message_id, error=result.error, sent_by=sent_by,
                       is_test=True)
    db.add(row)
    db.flush()
    if result.ok:
        _event(db, d, OutreachEventType.SENT, sent_by, to=S.SENT.value, version_id=current.version_id,
               send_id=row.id, details={"message_id": result.message_id, "test": True, "round": rounds + 1})
        _store_quality(db, d, row)
        agent.start_thread(db, d, row, token)  # reply from your test inbox to play the prospect
    else:
        _event(db, d, OutreachEventType.SEND_FAILED, sent_by, to=S.FAILED.value, version_id=current.version_id,
               send_id=row.id, details={"error": result.error, "test": True})
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise SendBlockedError("This draft was already sent.") from exc
    return detail(db, draft_id)


def _store_quality(db: Session, d: OutreachDraft, row: OutreachSend) -> None:
    """Deterministic quality-v2 score of what was sent, stored with its method version and weights."""
    value, criteria, _w = quality.score(d.original_subject, d.original_body, row.subject, row.body,
                                       get_settings().outreach_quality_weights)
    db.add(EmailQualityScore(draft_id=d.id, send_id=row.id, rubric_version=quality.METHOD_VERSION,
                             status=QualityScoreStatus.SCORED.value, score=value, criteria=criteria,
                             comparison=quality.comparison(d.original_subject, d.original_body, row.subject,
                                                           row.body),
                             provider="rules"))
    learning.record_send(db, d, row)  # feedback loop: capture and store what changed before sending


def _current(db: Session, d: OutreachDraft) -> CurrentContent:
    versions = _versions(db, [d.id]).get(d.id, [])
    v = versions[-1] if versions else None
    return CurrentContent(version_id=v.id if v else None, version_number=v.version_number if v else 0,
                          subject=v.subject if v else d.original_subject, body=v.body if v else d.original_body)


def insights(db: Session) -> InsightsOut:
    return InsightsOut.model_validate(insights_mod.build(db))


def draft_loop(db: Session, draft_id: uuid.UUID) -> DraftLoopOut:
    """One draft's path through the feedback loop: the learnings it was given, what each of its own decisions
    taught, and which later drafts were given those lessons. Read from stored rows only."""
    d = _draft(db, draft_id)
    details = d.generation_details or {}
    used = details.get("past_decisions_used") or []
    by_id = {r.id: r for r in db.scalars(select(OutreachLearning).where(OutreachLearning.id.in_(
        [uuid.UUID(u["learning_id"]) for u in used if u.get("learning_id")])))} if used else {}
    inputs = []
    for u in used:
        row = by_id.get(uuid.UUID(u["learning_id"])) if u.get("learning_id") else None
        inputs.append({"learning_id": row.id if row else None, "draft_id": u.get("draft_id"),
                       "company": u.get("company"), "decision": u.get("decision", "edited"),
                       "relevance": u.get("relevance"), "matched": u.get("matched") or [],
                       "delta_score": row.delta_score if row else None, "changes": row.changes if row else [],
                       "reason": row.reason if row else None})

    own = db.scalars(select(OutreachLearning).where(OutreachLearning.draft_id == d.id)
                     .order_by(OutreachLearning.created_at)).all()
    rounds = [{"learning_id": r.id, "round": i, "decision": r.decision, "delta_score": r.delta_score,
               "changes": r.changes, "reason": r.reason, "is_test": r.is_test, "created_at": r.created_at}
              for i, r in enumerate(own, start=1)]
    round_of = {str(r.id): i for i, r in enumerate(own, start=1)}

    reused = []
    if own:
        later = db.scalars(select(OutreachDraft).where(OutreachDraft.id != d.id,
                                                       OutreachDraft.created_at >= own[0].created_at)
                           .order_by(OutreachDraft.created_at)).all()
        names = {c.id: c.name for c in db.scalars(select(Company).where(
            Company.id.in_({x.company_id for x in later})))} if later else {}
        for x in later:
            for u in (x.generation_details or {}).get("past_decisions_used") or []:
                if u.get("learning_id") in round_of:
                    reused.append({"draft_id": x.id, "company_name": names.get(x.company_id),
                                   "round": round_of[u["learning_id"]], "relevance": u.get("relevance"),
                                   "matched": u.get("matched") or [], "created_at": x.created_at})
    return DraftLoopOut(
        draft_id=d.id, learns=d.provider != TEST_PROVIDER, method_version=learning.METHOD_VERSION,
        prompt_version=d.prompt_version,
        model_name=d.model_name, generated_at=d.generated_at, instructions=d.instructions,
        target_icp=details.get("target_icp"), inputs=inputs, rounds=rounds, reused_by=reused)


def learnings(db: Session, limit: int = 50) -> LearningsOut:
    """The feedback loop as it stands: a live count per stage, and the stored learnings, newest first."""
    rows = db.scalars(select(OutreachLearning).order_by(OutreachLearning.created_at.desc()).limit(limit)).all()
    names = {c.id: c.name for c in db.scalars(select(Company).where(
        Company.id.in_({r.company_id for r in rows})))} if rows else {}
    applied: dict[str, int] = {}
    drafted = 0
    for details in db.scalars(select(OutreachDraft.generation_details)):
        drafted += 1
        for u in (details or {}).get("past_decisions_used") or []:
            if u.get("learning_id"):
                applied[u["learning_id"]] = applied.get(u["learning_id"], 0) + 1
    total = db.scalar(select(func.count()).select_from(OutreachLearning)) or 0
    edited = db.scalar(select(func.count()).select_from(OutreachLearning)
                       .where(OutreachLearning.decision == "edited")) or 0
    parts: dict[str, int] = {k: 0 for k in learning.PART_LABELS}
    for r in rows:
        for c in r.changes:
            parts[c["part"]] = parts.get(c["part"], 0) + 1
    stages = [
        {"key": "act", "label": "Act", "detail": "Gemini drafts the email", "count": drafted},
        {"key": "signal", "label": "Signal", "detail": "Delta between draft and sent email", "count": total},
        {"key": "capture", "label": "Capture", "detail": "Hook, angle, CTA, subject and length changes",
         "count": edited},
        {"key": "store", "label": "Store", "detail": "Before/after pairs in Postgres", "count": total},
        {"key": "retrieve", "label": "Retrieve", "detail": "Closest-ICP examples for the next draft",
         "count": len(applied)},
        {"key": "apply", "label": "Apply", "detail": "Injected into the next drafting prompt",
         "count": sum(applied.values())},
    ]
    return LearningsOut(
        method_version=learning.METHOD_VERSION, examples_per_draft=get_settings().outreach_learning_examples,
        stages=stages, part_counts=parts,
        learnings=[{"id": r.id, "draft_id": r.draft_id, "company_id": r.company_id,
                    "company_name": names.get(r.company_id), "decision": r.decision, "delta_score": r.delta_score,
                    "icp": r.icp, "changes": r.changes, "reason": r.reason, "is_test": r.is_test,
                    "times_applied": applied.get(str(r.id), 0), "created_at": r.created_at} for r in rows])


# ============================================================================ comparison


def compare(db: Session, draft_id: uuid.UUID, version_id: uuid.UUID | None) -> CompareOut:
    d = _draft(db, draft_id)
    versions = _versions(db, [d.id]).get(d.id, [])
    if not versions:
        raise NoEditsError("This draft has not been edited yet; there is nothing to compare.")
    v = versions[-1] if version_id is None else next((x for x in versions if x.id == version_id), None)
    if v is None:
        raise NotFoundError("Version not found for this draft.")
    align = diff.sentence_alignment(d.original_body, v.body)
    counts = diff.count_changes(d.original_body, v.body)
    sc = _scores(db, [d.id]).get(v.id)
    sections = []
    if sc:
        structural = next((p for p in sc.breakdown.get("parameters", []) if p["key"] == "structural"), None)
        sections = (structural or {}).get("details", {}).get("sections", [])
    return CompareOut(
        draft_id=d.id, original_subject=d.original_subject, original_body=d.original_body, version_id=v.id,
        version_number=v.version_number, edited_subject=v.subject, edited_body=v.body,
        subject_diff=diff.word_diff(d.original_subject, v.subject), body_diff=diff.word_diff(d.original_body, v.body),
        sentences=align["sentences"], sentence_counts=align["counts"],
        change_counts={"insertions": counts.insertions, "deletions": counts.deletions,
                       "replacements": counts.replacements, "words_added": counts.words_added,
                       "words_removed": counts.words_removed, "words_original": counts.words_original,
                       "words_edited": counts.words_edited, "similarity": counts.ratio},
        replaced_phrases=diff.replaced_phrases(d.original_body, v.body), sections=sections, score=_score_out(sc))


# ============================================================================ eligibility, overview, config


def eligible(db: Session) -> list[EligibleItem]:
    company_ids = list(db.scalars(select(HumanDecision.company_id).where(HumanDecision.decision_type.in_(
        [DecisionType.APPROVE_CONTACT.value, DecisionType.SELECT_CONTACT.value])).distinct()))
    items = []
    for cid in company_ids:
        if contact_service.effective_icp_status(db, cid) != QualificationStatus.QUALIFIED.value:
            continue
        chosen = selected_contact(db, cid)
        if chosen is None:
            continue
        company = db.get(Company, cid)
        drafts = db.scalars(select(OutreachDraft).where(OutreachDraft.company_id == cid)
                            .order_by(OutreachDraft.created_at.desc())).all()
        items.append(EligibleItem(
            company_id=cid, company_name=company.name, domain=company.domain, contact_id=chosen.contact_id,
            contact_name=chosen.full_name, contact_title=chosen.job_title, email=chosen.email,
            email_status=chosen.email_verification_status, drafts=len(drafts),
            latest_draft_id=drafts[0].id if drafts else None,
            latest_draft_status=drafts[0].status if drafts else None, drafting=latest_run(db, cid)))
    # Companies that have hand-written test drafts, addressed to the placeholder test recipient.
    listed = {i.company_id for i in items}
    for d in db.scalars(select(OutreachDraft).where(OutreachDraft.provider == TEST_PROVIDER)
                        .order_by(OutreachDraft.created_at.desc())):
        if d.company_id in listed:
            continue
        listed.add(d.company_id)
        company = db.get(Company, d.company_id)
        n = db.scalar(select(func.count()).select_from(OutreachDraft).where(OutreachDraft.company_id == d.company_id))
        items.append(EligibleItem(
            company_id=d.company_id, company_name=company.name, domain=company.domain, contact_id=d.contact_id,
            contact_name=d.recipient_name, contact_title=None, email=d.recipient_email, email_status=None,
            drafts=n, latest_draft_id=d.id, latest_draft_status=d.status, drafting=None, is_test=True))
    items.sort(key=lambda i: (i.drafts > 0, i.company_name.lower()))
    return items


def overview(db: Session) -> OverviewOut:
    counts = dict(db.execute(select(OutreachDraft.status, func.count()).group_by(OutreachDraft.status)).all())
    scores = queue(db).items
    scored = [i.disagreement_score for i in scores if i.disagreement_score is not None]
    return OverviewOut(
        total=sum(counts.values()), counts={s.value: counts.get(s.value, 0) for s in S},
        awaiting_action=sum(counts.get(s.value, 0) for s in (S.AWAITING_REVIEW, S.IN_REVIEW, S.EDITED,
                                                             S.READY_TO_SEND, S.FAILED)),
        scored=len(scored), average_score=round(sum(scored) / len(scored), 1) if scored else None,
        eligible_companies=len(eligible(db)))


def config() -> OutreachConfigOut:
    settings = get_settings()
    ai = bool((settings.gemini_api_key or "").strip())
    return OutreachConfigOut(
        ai_configured=ai, prompt_version=PROMPT_VERSION, sending=sending_config(),
        methodology=MethodologyOut(
            version=scoring.METHODOLOGY_VERSION, weights=scoring.validate_weights(settings.outreach_weights),
            parameters=scoring.PARAMETERS,
            levels=[{"max": u, "key": k, "label": lab, "explanation": t} for u, k, lab, t in scoring.LEVELS],
            interpretation=scoring.INTERPRETATION, sections_rules_version=RULES_VERSION))
