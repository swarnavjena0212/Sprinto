"""Buying-signal analysis: start runs, read signals, overview across companies."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from functools import partial

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import ConflictError, NotFoundError
from app.models import BuyingSignal, Company, HumanDecision, IcpAssessment, SourceRetrieval, WorkflowExecution
from app.models.enums import ExecutionStatus, Freshness, SignalStatus
from app.qualification.llm import LLMProvider
from app.schemas.research import DecisionOut, EvidenceOut
from app.schemas.signals import (
    CompanySignalSummary,
    SignalDetailOut,
    SignalOut,
    SignalRunOut,
    SignalsOverviewOut,
    SourceRetrievalOut,
)
from app.services import ai_runs
from app.signals.graph import WORKFLOW_NAME, run_signal_analysis
from app.signals.scoring import freshness
from app.signals.sources import FetcherPool


class AssessmentRequiredError(ConflictError):
    code = "assessment_required"


class AlreadyAnalysedError(ConflictError):
    code = "already_analysed"


def default_fetcher_pool() -> FetcherPool:
    return FetcherPool()


def start(db: Session, company_id: uuid.UUID, *, runner, provider_factory: Callable[[], LLMProvider],
          pool_factory: Callable[[], FetcherPool], refresh: bool, adapters=None) -> SignalRunOut:
    company = ai_runs.lock_company(db, company_id)
    if not db.scalar(select(IcpAssessment.id).where(IcpAssessment.company_id == company.id).limit(1)):
        db.rollback()
        raise AssessmentRequiredError("Run ICP qualification first; buying-signal analysis follows the ICP assessment.")
    if not refresh and db.scalar(select(WorkflowExecution.id).where(
            WorkflowExecution.company_id == company.id, WorkflowExecution.workflow_name == WORKFLOW_NAME,
            WorkflowExecution.status.in_([ExecutionStatus.COMPLETED.value,
                                          ExecutionStatus.PARTIALLY_COMPLETED.value])).limit(1)):
        db.rollback()
        raise AlreadyAnalysedError("Signals were already analysed. Use refresh to research again; existing signals "
                                   "are kept.")
    provider = provider_factory()
    ex = ai_runs.create_run(db, company.id, WORKFLOW_NAME, "Buying-signal analysis")

    def job():
        pool = pool_factory()
        try:
            run_signal_analysis(ex.id, company.id, session_factory=runner.session_factory, provider=provider,
                                fetcher_for=pool, adapters=adapters)
        finally:
            pool.close()

    runner.submit(job)
    db.expire_all()
    return run_out(db, db.get(WorkflowExecution, ex.id))


def run_out(db: Session, ex: WorkflowExecution) -> SignalRunOut:
    sources = db.scalars(select(SourceRetrieval).where(SourceRetrieval.execution_id == ex.id)
                         .order_by(SourceRetrieval.retrieved_at)).all()
    return SignalRunOut(
        id=ex.id, company_id=ex.company_id, workflow_name=ex.workflow_name, status=ex.status,
        created_at=ex.created_at, started_at=ex.started_at, completed_at=ex.completed_at,
        error_details=ex.error_details, details=ex.details or {},
        sources=[SourceRetrievalOut.model_validate(s) for s in sources],
    )


def latest_run(db: Session, company_id: uuid.UUID) -> SignalRunOut | None:
    ex = ai_runs.latest_run(db, company_id, WORKFLOW_NAME)
    return run_out(db, ex) if ex else None


def _reviews(db: Session, signal_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[HumanDecision]]:
    out: dict[uuid.UUID, list[HumanDecision]] = {}
    if signal_ids:
        for d in db.scalars(select(HumanDecision).where(HumanDecision.signal_id.in_(signal_ids))
                            .order_by(HumanDecision.decided_at)):
            out.setdefault(d.signal_id, []).append(d)
    return out


def to_out(s: BuyingSignal, signal_reviews: list[HumanDecision], cls=SignalOut, **extra) -> SignalOut:
    latest = signal_reviews[-1] if signal_reviews else None
    return cls(
        id=s.id, company_id=s.company_id, category=s.category, description=s.description, status=s.status,
        observation_type=s.observation_type, compliance_stage=s.compliance_stage,
        relevance_explanation=s.relevance_explanation, uncertainty=s.uncertainty, contradictions=s.contradictions or [],
        signal_score=s.signal_score, strength=s.strength, score_components=s.score_components or {},
        scoring_version=s.scoring_version, scored_at=s.scored_at, confidence=s.confidence,
        published_at=s.published_at, published_date_source=s.published_date_source, retrieved_at=s.retrieved_at,
        freshness_at_detection=s.freshness, freshness=freshness(s.published_at), source_name=s.source_name,
        source_url=s.source_url, model_name=s.model_name, prompt_version=s.prompt_version,
        execution_id=s.execution_id, detected_at=s.detected_at, last_seen_at=s.last_seen_at,
        evidence_id=s.evidence_id, evidence_ids=[e.id for e in s.evidence],
        review=DecisionOut.model_validate(latest) if latest else None,
        effective_status=latest.signal_status if latest and latest.signal_status else s.status, **extra,
    )


def _timeline_key(s: BuyingSignal):
    # Chronological by publication date (newest first); unknown dates after dated ones, by detection time.
    return (s.published_at is None, -(s.published_at or s.detected_at).timestamp())


def list_signals(db: Session, company_id: uuid.UUID, *, category: str | None = None,
                 include_rejected: bool = False) -> list[SignalOut]:
    q = select(BuyingSignal).where(BuyingSignal.company_id == company_id).options(selectinload(BuyingSignal.evidence))
    if category:
        q = q.where(BuyingSignal.category == category)
    rows = sorted(db.scalars(q).all(), key=_timeline_key)
    reviews = _reviews(db, [s.id for s in rows])
    out = [to_out(s, reviews.get(s.id, [])) for s in rows]
    if not include_rejected:
        out = [s for s in out if s.effective_status != SignalStatus.REJECTED_CANDIDATE]
    return out


def get_signal(db: Session, company_id: uuid.UUID, signal_id: uuid.UUID) -> SignalDetailOut:
    s = db.scalar(select(BuyingSignal).where(BuyingSignal.id == signal_id, BuyingSignal.company_id == company_id)
                  .options(selectinload(BuyingSignal.evidence)))
    if s is None:
        raise NotFoundError("Signal not found.")
    reviews = _reviews(db, [s.id]).get(s.id, [])
    return to_out(s, reviews, SignalDetailOut,
                  evidence=[EvidenceOut.model_validate(e) for e in s.evidence],
                  reviews=[DecisionOut.model_validate(d) for d in reviews])


def overview(db: Session, *, category: str | None = None, limit_recent: int = 20) -> SignalsOverviewOut:
    q = select(BuyingSignal).options(selectinload(BuyingSignal.evidence))
    if category:
        q = q.where(BuyingSignal.category == category)
    rows = db.scalars(q).all()
    reviews = _reviews(db, [s.id for s in rows])
    signals = [to_out(s, reviews.get(s.id, [])) for s in rows]
    signals = [s for s in signals if s.effective_status != SignalStatus.REJECTED_CANDIDATE]
    companies = {c.id: c for c in db.scalars(select(Company).where(Company.id.in_({s.company_id for s in signals})))}
    analysed = len(set(db.scalars(select(WorkflowExecution.company_id).where(
        WorkflowExecution.workflow_name == WORKFLOW_NAME)).all()))
    latest_icp: dict[uuid.UUID, IcpAssessment] = {}
    for a in db.scalars(select(IcpAssessment).where(IcpAssessment.company_id.in_(list(companies)))
                        .order_by(IcpAssessment.assessed_at)):
        latest_icp[a.company_id] = a
    recent = {Freshness.FRESH, Freshness.RECENT}
    per_company: dict[uuid.UUID, list[SignalOut]] = {}
    for s in signals:
        per_company.setdefault(s.company_id, []).append(s)
    summaries = []
    for cid, items in per_company.items():
        c, icp = companies[cid], latest_icp.get(cid)
        scores = [s.signal_score for s in items if s.signal_score is not None]
        dates = [s.published_at for s in items if s.published_at]
        summaries.append(CompanySignalSummary(
            company_id=cid, company_name=c.name, domain=c.domain, signals=len(items),
            fresh_signals=sum(1 for s in items if s.freshness == Freshness.FRESH),
            strongest_score=max(scores) if scores else None, latest_published_at=max(dates) if dates else None,
            needs_review=sum(1 for s in items if s.effective_status == SignalStatus.NEEDS_REVIEW),
            icp_status=icp.qualification_status if icp else None, icp_score=icp.icp_score if icp else None))
    summaries.sort(key=lambda x: (-(x.strongest_score or -1), x.company_name))
    by_category: dict[str, int] = {}
    for s in signals:
        by_category[s.category] = by_category.get(s.category, 0) + 1
    recent_signals = sorted(signals, key=lambda s: (s.published_at is None, -(s.published_at or s.detected_at)
                                                    .timestamp()))[:limit_recent]
    return SignalsOverviewOut(
        total_signals=len(signals),
        fresh_signals=sum(1 for s in signals if s.freshness == Freshness.FRESH),
        high_strength_signals=sum(1 for s in signals if s.strength == "strong"),
        signals_requiring_review=sum(1 for s in signals if s.effective_status == SignalStatus.NEEDS_REVIEW),
        companies_with_recent_activity=sum(1 for items in per_company.values()
                                           if any(s.freshness in recent for s in items)),
        companies_analysed=analysed, by_category=by_category, companies=summaries, recent_signals=recent_signals)
