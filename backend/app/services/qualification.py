"""ICP qualification: start runs, read assessments and their history."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from functools import partial

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import ConflictError
from app.models import Company, HumanDecision, IcpAssessment, WorkflowExecution
from app.discovery.research import WORKFLOW_NAME as DISCOVERY_WORKFLOW
from app.models.enums import ExecutionStatus
from app.qualification.graph import WORKFLOW_NAME, run_qualification
from app.qualification.llm import LLMProvider
from app.schemas.qualification import (
    AgentRunOut,
    AssessmentDetailOut,
    AssessmentSummaryOut,
    QualificationQueueItem,
)
from app.schemas.research import DecisionOut, EvidenceOut
from app.services import ai_runs


class AlreadyAssessedError(ConflictError):
    code = "already_assessed"


def start(db: Session, company_id: uuid.UUID, *, runner, provider_factory: Callable[[], LLMProvider],
          reassess: bool) -> AgentRunOut:
    company = ai_runs.lock_company(db, company_id)
    if not ai_runs.has_completed_research(db, company.id):
        db.rollback()
        raise ai_runs.ResearchRequiredError(
            "Run website discovery for this company first; qualification only uses retrieved evidence."
        )
    if not reassess and db.scalar(select(IcpAssessment.id).where(IcpAssessment.company_id == company.id).limit(1)):
        db.rollback()
        raise AlreadyAssessedError(
            "This company already has an ICP assessment. Use reassess to create a new one; earlier ones are kept."
        )
    provider = provider_factory()  # raises a 503 configuration error before anything is recorded
    ex = ai_runs.create_run(db, company.id, WORKFLOW_NAME, "ICP qualification")
    runner.submit(partial(run_qualification, ex.id, company.id, session_factory=runner.session_factory,
                          provider=provider))
    db.refresh(ex)
    return run_out(db, ex)


def run_out(db: Session, ex: WorkflowExecution) -> AgentRunOut:
    out = AgentRunOut.model_validate(ex)
    out.result_id = db.scalar(select(IcpAssessment.id).where(IcpAssessment.execution_id == ex.id))
    return out


def latest_run(db: Session, company_id: uuid.UUID) -> AgentRunOut | None:
    ex = ai_runs.latest_run(db, company_id, WORKFLOW_NAME)
    return run_out(db, ex) if ex else None


def history(db: Session, company_id: uuid.UUID) -> list[AssessmentSummaryOut]:
    rows = db.scalars(select(IcpAssessment).where(IcpAssessment.company_id == company_id)
                      .order_by(IcpAssessment.assessed_at.desc(), IcpAssessment.created_at.desc())).all()
    return [AssessmentSummaryOut.model_validate(a) for a in rows]


def detail(db: Session, company_id: uuid.UUID, assessment_id: uuid.UUID | None = None) -> AssessmentDetailOut | None:
    q = select(IcpAssessment).where(IcpAssessment.company_id == company_id).options(
        selectinload(IcpAssessment.evidence))
    if assessment_id is not None:
        q = q.where(IcpAssessment.id == assessment_id)
    a = db.scalar(q.order_by(IcpAssessment.assessed_at.desc(), IcpAssessment.created_at.desc()).limit(1))
    if a is None:
        return None
    reviews = db.scalars(select(HumanDecision).where(HumanDecision.assessment_id == a.id)
                         .order_by(HumanDecision.decided_at)).all()
    llm = a.llm_metadata or {}
    return AssessmentDetailOut(
        **AssessmentSummaryOut.model_validate(a).model_dump(),
        explanation=a.explanation,
        dimensions=a.dimensions or {},
        supporting_reasons=a.supporting_reasons or [],
        missing_information=a.missing_information or [],
        contradictions=a.contradictions or [],
        recommended_action=a.recommended_action,
        model_recommendation=a.model_recommendation,
        scoring_details=a.scoring_details or {},
        validation_issues=a.validation_issues or [],
        # Execution metadata only; no prompt or response text is stored.
        llm_metadata={k: llm.get(k) for k in ("provider", "model", "latency_ms", "usage", "transport_attempts",
                                               "graph_attempts", "malformed_responses", "ignored_instructions",
                                               "evidence_items_in_prompt") if k in llm},
        execution_id=a.execution_id,
        supporting_evidence_ids=[e.id for e in a.evidence],
        evidence=[EvidenceOut.model_validate(e) for e in sorted(a.evidence, key=lambda e: (e.category, str(e.id)))],
        reviews=[DecisionOut.model_validate(d) for d in reviews],
    )


def queue(db: Session) -> list[QualificationQueueItem]:
    """Every company with its research state, latest qualification run and latest assessment."""
    companies = db.scalars(select(Company).order_by(Company.name)).all()
    researched = set(db.scalars(select(WorkflowExecution.company_id).where(
        WorkflowExecution.workflow_name == DISCOVERY_WORKFLOW,
        WorkflowExecution.status.in_([ExecutionStatus.COMPLETED.value, ExecutionStatus.PARTIALLY_COMPLETED.value]))))
    runs: dict = {}
    for ex in db.scalars(select(WorkflowExecution).where(WorkflowExecution.workflow_name == WORKFLOW_NAME)
                         .order_by(WorkflowExecution.created_at)):
        runs[ex.company_id] = ex
    latest: dict = {}
    for a in db.scalars(select(IcpAssessment).order_by(IcpAssessment.assessed_at, IcpAssessment.created_at)):
        latest[a.company_id] = a
    reviews: dict = {}
    ids = [a.id for a in latest.values()]
    if ids:
        for d in db.scalars(select(HumanDecision).where(HumanDecision.assessment_id.in_(ids))
                            .order_by(HumanDecision.decided_at)):
            reviews[d.assessment_id] = d
    out = []
    for c in companies:
        a, run = latest.get(c.id), runs.get(c.id)
        review = reviews.get(a.id) if a else None
        out.append(QualificationQueueItem(
            company_id=c.id, company_name=c.name, domain=c.domain, research_completed=c.id in researched,
            latest_run_status=run.status if run else None, latest_run_error=run.error_details if run else None,
            assessment=AssessmentSummaryOut.model_validate(a) if a else None,
            reviewer_decision=review.decision_type if review else None,
            reviewer_status=review.qualification_status if review else None))
    return out
