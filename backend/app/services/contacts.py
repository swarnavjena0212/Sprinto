"""Contact intelligence: start discovery, read contacts and the recommendation, verify emails."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import or_, select

from app.outreach.markers import TEST_CONTACT_SOURCE
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.contacts.enrichment import Enrichment, apply_finder, apply_verification, now
from app.contacts.graph import WORKFLOW_NAME, run_contact_discovery
from app.contacts.hunter import HunterClient
from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.models import (
    Company,
    Contact,
    ContactObservation,
    EnrichmentRequest,
    HumanDecision,
    IcpAssessment,
    WorkflowExecution,
)
from app.models.enums import (
    ContactReviewStatus,
    DecisionType,
    EmailVerificationStatus,
    ExecutionStatus,
    ProviderStatus,
    QualificationStatus,
)
from app.qualification.llm import AINotConfiguredError, LLMProvider
from app.schemas.contacts import (
    ContactDetailOut,
    ContactOut,
    ContactsOverviewItem,
    ContactsOverviewOut,
    EnrichmentRequestOut,
    ObservationOut,
    RecommendationOut,
    RecommendedContact,
)
from app.schemas.research import DecisionOut, EvidenceOut
from app.services import ai_runs
from app.services import signals as signal_service
from app.signals.sources import FetcherPool


class QualificationRequiredError(ConflictError):
    code = "qualification_required"


class NoEmailError(ConflictError):
    code = "no_email"


class EmailProviderNotConfiguredError(AppError):
    status_code = 503
    code = "email_verification_not_configured"


class EmailProviderError(AppError):
    status_code = 502
    code = "email_provider_error"


class EmailProviderRateLimitedError(AppError):
    status_code = 429
    code = "email_provider_rate_limited"


# ============================================================================ start


def effective_icp_status(db: Session, company_id: uuid.UUID) -> str | None:
    """The latest assessment's status, or the reviewer's own verdict on it when one was recorded."""
    a = db.scalar(select(IcpAssessment).where(IcpAssessment.company_id == company_id)
                  .order_by(IcpAssessment.assessed_at.desc()).limit(1))
    if a is None:
        return None
    verdict = db.scalar(select(HumanDecision.qualification_status).where(
        HumanDecision.assessment_id == a.id, HumanDecision.qualification_status.is_not(None))
        .order_by(HumanDecision.decided_at.desc()).limit(1))
    return verdict or a.qualification_status


def start(db: Session, company_id: uuid.UUID, *, runner, provider_factory: Callable[[], LLMProvider],
          pool_factory: Callable[[], FetcherPool], hunter_factory: Callable[[], HunterClient | None],
          adapters_factory=None) -> signal_service.SignalRunOut:
    company = ai_runs.lock_company(db, company_id)
    status = effective_icp_status(db, company.id)
    if status != QualificationStatus.QUALIFIED.value:
        db.rollback()
        raise QualificationRequiredError(
            "Contact discovery runs for ICP-qualified companies. " + (
                "This company has no ICP assessment yet." if status is None else
                f"Its current ICP status is '{status.replace('_', ' ')}'; a reviewer can override it to qualified."),
            details={"icp_status": status})
    try:
        provider = provider_factory()
    except AINotConfiguredError:
        provider = None  # discovery and ranking are deterministic; AI interpretation is skipped and recorded
    ex = ai_runs.create_run(db, company.id, WORKFLOW_NAME, "Contact discovery")
    hunter = hunter_factory()

    def job():
        pool = pool_factory()
        try:
            run_contact_discovery(ex.id, company.id, session_factory=runner.session_factory, provider=provider,
                                  fetcher_for=pool, hunter=hunter, adapters_factory=adapters_factory)
        finally:
            pool.close()
            if hunter is not None:
                hunter.close()

    runner.submit(job)
    db.expire_all()
    return signal_service.run_out(db, db.get(WorkflowExecution, ex.id))


def latest_run(db: Session, company_id: uuid.UUID):
    ex = ai_runs.latest_run(db, company_id, WORKFLOW_NAME)
    return signal_service.run_out(db, ex) if ex else None


# ============================================================================ read


def _reviews(db: Session, company_ids: list[uuid.UUID]) -> list[HumanDecision]:
    if not company_ids:
        return []
    return list(db.scalars(select(HumanDecision).where(
        HumanDecision.company_id.in_(company_ids),
        HumanDecision.decision_type.in_([DecisionType.APPROVE_CONTACT.value, DecisionType.SELECT_CONTACT.value,
                                         DecisionType.REJECT_CONTACT.value,
                                         DecisionType.MARK_CONTACTS_INCOMPLETE.value]))
        .order_by(HumanDecision.decided_at)))


def _latest_by_contact(reviews: list[HumanDecision]) -> dict[uuid.UUID, HumanDecision]:
    out: dict[uuid.UUID, HumanDecision] = {}
    for d in reviews:
        if d.contact_id:
            out[d.contact_id] = d
    return out


def to_out(c: Contact, review: HumanDecision | None, cls=ContactOut, **extra) -> ContactOut:
    data = {k: getattr(c, k) for k in ContactOut.model_fields if hasattr(c, k) and k not in ("evidence_ids",)}
    data.update(evidence_ids=[e.id for e in c.evidence], responsibilities=c.responsibilities or [],
                uncertainties=c.uncertainties or [], conflicts=c.conflicts or [],
                score_components=c.score_components or {},
                review_status=review.contact_status if review else None,
                review=DecisionOut.model_validate(review) if review else None)
    data.update(extra)
    return cls(**data)


def _ordered(contacts: list[Contact]) -> list[Contact]:
    return sorted(contacts, key=lambda c: (not c.still_listed, c.rank is None, c.rank or 0,
                                           -(c.overall_score or 0), c.full_name))


def list_contacts(db: Session, company_id: uuid.UUID, *, include_rejected: bool = True) -> list[ContactOut]:
    contacts = db.scalars(select(Contact).where(Contact.company_id == company_id, or_(Contact.source_name.is_(None), Contact.source_name != TEST_CONTACT_SOURCE))
                          .options(selectinload(Contact.evidence))).all()
    latest = _latest_by_contact(_reviews(db, [company_id]))
    out = [to_out(c, latest.get(c.id)) for c in _ordered(list(contacts))]
    if not include_rejected:
        out = [c for c in out if c.review_status != ContactReviewStatus.REJECTED]
    return out


def get_contact(db: Session, company_id: uuid.UUID, contact_id: uuid.UUID) -> ContactDetailOut:
    c = db.scalar(select(Contact).where(Contact.id == contact_id, Contact.company_id == company_id)
                  .options(selectinload(Contact.evidence)))
    if c is None:
        raise NotFoundError("Contact not found.")
    return _detail(db, c)


def _detail(db: Session, c: Contact) -> ContactDetailOut:
    reviews = [d for d in _reviews(db, [c.company_id]) if d.contact_id == c.id]
    observations = db.scalars(select(ContactObservation).where(ContactObservation.contact_id == c.id)
                              .order_by(ContactObservation.observed_at, ContactObservation.source_name)).all()
    requests = db.scalars(select(EnrichmentRequest).where(EnrichmentRequest.contact_id == c.id)
                          .order_by(EnrichmentRequest.requested_at)).all()
    return to_out(c, reviews[-1] if reviews else None, ContactDetailOut,
                  evidence=[EvidenceOut.model_validate(e) for e in c.evidence],
                  observations=[ObservationOut.model_validate(o) for o in observations],
                  reviews=[DecisionOut.model_validate(d) for d in reviews],
                  enrichment_requests=[EnrichmentRequestOut.model_validate(r) for r in requests])


def _summary(c: ContactOut) -> RecommendedContact:
    return RecommendedContact(
        contact_id=c.id, full_name=c.full_name, job_title=c.job_title, department=c.department,
        profile_url=c.profile_url, role_relevance=c.role_relevance,
        responsibility_alignment=c.responsibility_alignment, responsibility_basis=c.responsibility_basis,
        responsibilities=c.responsibilities, confidence=c.contact_confidence, overall_score=c.overall_score,
        selection_reason=c.selection_reason, uncertainties=c.uncertainties, supporting_evidence_ids=c.evidence_ids,
        email=c.email, email_verification_status=c.email_verification_status, review_status=c.review_status)


def _choice(contacts: list[ContactOut], reviews: list[HumanDecision]):
    """(recommended, recommended_by, ai_recommended). The reviewer's latest approve/select wins, unless that
    person was later rejected; otherwise the ranking's choice, unless the reviewer rejected it."""
    by_id = {c.id: c for c in contacts}
    ai = next((c for c in contacts if c.recommendation == "recommended" and c.still_listed), None)
    for d in reversed(reviews):
        if d.decision_type in (DecisionType.APPROVE_CONTACT.value, DecisionType.SELECT_CONTACT.value):
            c = by_id.get(d.contact_id)
            if c is not None and c.review_status in (ContactReviewStatus.APPROVED, ContactReviewStatus.SELECTED):
                return c, "reviewer", ai
    if ai is not None and ai.review_status != ContactReviewStatus.REJECTED:
        return ai, "ranking", ai
    return None, "none", ai


def discovery_status(ex: WorkflowExecution | None, reviews: list[HumanDecision]) -> str:
    if ex is None:
        return "not_started"
    status = ExecutionStatus(ex.status)
    if not status.is_terminal:
        return "running"
    incomplete = [d for d in reviews if d.decision_type == DecisionType.MARK_CONTACTS_INCOMPLETE.value]
    if incomplete and ex.completed_at and incomplete[-1].decided_at >= ex.completed_at:
        return "marked_incomplete"
    if status != ExecutionStatus.FAILED and not (ex.details or {}).get("ranking"):
        return "no_contacts_found"
    return status.value


def recommendation(db: Session, company_id: uuid.UUID) -> RecommendationOut:
    reviews = _reviews(db, [company_id])
    contacts = list_contacts(db, company_id)
    rec, by, ai = _choice(contacts, reviews)
    ex = ai_runs.latest_run(db, company_id, WORKFLOW_NAME)
    details = (ex.details or {}) if ex else {}
    others = [c for c in contacts if (rec is None or c.id != rec.id) and c.still_listed
              and c.recommendation in ("recommended", "alternative")]
    return RecommendationOut(
        company_id=company_id, recommended_contact=_summary(rec) if rec else None, recommended_by=by,
        ai_recommended_contact=_summary(ai) if ai else None, other_candidates=[_summary(c) for c in others],
        contact_discovery_status=discovery_status(ex, reviews),
        missing_information=details.get("missing_information", []), departments=details.get("departments", []),
        interpretation=details.get("interpretation", {}), summary=details.get("summary"),
        run=signal_service.run_out(db, ex) if ex else None)


def overview(db: Session) -> ContactsOverviewOut:
    contacts = db.scalars(select(Contact).where(or_(Contact.source_name.is_(None), Contact.source_name != TEST_CONTACT_SOURCE)).options(selectinload(Contact.evidence))).all()
    company_ids = list({c.company_id for c in contacts})
    companies = {c.id: c for c in db.scalars(select(Company).where(Company.id.in_(company_ids)))}
    reviews = _reviews(db, company_ids)
    latest = _latest_by_contact(reviews)
    per: dict[uuid.UUID, list[ContactOut]] = {}
    for c in _ordered(list(contacts)):
        per.setdefault(c.company_id, []).append(to_out(c, latest.get(c.id)))
    items = []
    for cid, outs in per.items():
        co_reviews = [d for d in reviews if d.company_id == cid]
        rec, by, _ai = _choice(outs, co_reviews)
        items.append(ContactsOverviewItem(
            company_id=cid, company_name=companies[cid].name, domain=companies[cid].domain,
            contacts=sum(1 for c in outs if c.still_listed and c.review_status != ContactReviewStatus.REJECTED),
            recommended_contact=rec.full_name if rec else None, recommended_title=rec.job_title if rec else None,
            recommended_by=by,
            verified_emails=sum(1 for c in outs if c.email_verification_status == EmailVerificationStatus.VERIFIED),
            needs_review=sum(1 for c in outs if _needs_review(c)),
            discovery_status=discovery_status(ai_runs.latest_run(db, cid, WORKFLOW_NAME), co_reviews)))
    items.sort(key=lambda i: i.company_name.lower())
    flat = [c for outs in per.values() for c in outs]
    return ContactsOverviewOut(
        contacts_discovered=sum(1 for c in flat if c.still_listed),
        companies_with_contacts=sum(1 for i in items if i.contacts),
        verified_emails=sum(1 for c in flat if c.email_verification_status == EmailVerificationStatus.VERIFIED),
        contacts_requiring_review=sum(1 for c in flat if _needs_review(c)), companies=items)


def _needs_review(c: ContactOut) -> bool:
    """Recommended or alternative people a reviewer has not decided on and whose record has open questions."""
    return (c.still_listed and c.review_status is None and c.recommendation in ("recommended", "alternative")
            and bool(c.conflicts or c.is_outdated or c.contact_confidence == "low"
                     or c.recommendation == "recommended"))


# ============================================================================ email operations


def _contact_for_email(db: Session, contact_id: uuid.UUID, hunter: HunterClient | None) -> Contact:
    c = db.scalar(select(Contact).where(Contact.id == contact_id).options(selectinload(Contact.evidence)))
    if c is None:
        raise NotFoundError("Contact not found.")
    if hunter is None:
        raise EmailProviderNotConfiguredError(
            "Email discovery and verification need a Hunter.io API key. Set HUNTER_API_KEY in backend/.env and restart "
            "the backend. Contact discovery itself works without it.", details={"setting": "HUNTER_API_KEY"})
    return c


def _raise_for(outcome, action: str) -> None:
    if outcome.status == ProviderStatus.RATE_LIMITED:
        raise EmailProviderRateLimitedError(f"Hunter.io rate limit reached during {action}; try again in a minute.")
    if outcome.status in (ProviderStatus.FAILED, ProviderStatus.QUOTA_EXCEEDED, ProviderStatus.PENDING):
        raise EmailProviderError(f"{action.capitalize()} did not complete: {outcome.error or outcome.status}. "
                                 "Nothing was changed.", details={"provider_status": outcome.status})


def verify_email(db: Session, session_factory: sessionmaker, contact_id: uuid.UUID, *,
                 hunter_factory: Callable[[], HunterClient | None], force: bool) -> ContactDetailOut:
    hunter = hunter_factory()
    try:
        c = _contact_for_email(db, contact_id, hunter)
        if not c.email:
            raise NoEmailError("This contact has no professional email address to verify. Run email discovery first.")
        settings = get_settings()
        fresh = (c.email_verified_at is not None and c.email_verified_at >= now() - timedelta(
            days=settings.hunter_cache_days))
        if not force and fresh:
            return _detail(db, c)  # recent result kept; no new paid call
        outcome = Enrichment(session_factory, hunter, company_id=c.company_id,
                             cache_days=settings.hunter_cache_days).email_verifier(c.id, c.email, force=force)
        _raise_for(outcome, "email verification")
        apply_verification(c, outcome)
        db.commit()
        db.refresh(c)
        return _detail(db, c)
    finally:
        if hunter is not None:
            hunter.close()


def find_email(db: Session, session_factory: sessionmaker, contact_id: uuid.UUID, *,
               hunter_factory: Callable[[], HunterClient | None]) -> ContactDetailOut:
    hunter = hunter_factory()
    try:
        c = _contact_for_email(db, contact_id, hunter)
        if c.email:
            return _detail(db, c)
        company = db.get(Company, c.company_id)
        first, _, last = c.full_name.partition(" ")
        outcome = Enrichment(session_factory, hunter, company_id=c.company_id,
                             cache_days=get_settings().hunter_cache_days).email_finder(c.id, company.domain, first,
                                                                                      last)
        _raise_for(outcome, "email discovery")
        apply_finder(c, outcome, company.domain)
        db.commit()
        db.refresh(c)
        return _detail(db, c)
    finally:
        if hunter is not None:
            hunter.close()
