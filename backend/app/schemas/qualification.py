"""API schemas for ICP qualification (Part 5)."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.models.enums import AssessedBy, Confidence, DimensionStatus, ExecutionStatus, QualificationStatus
from app.schemas.common import ApiModel
from app.schemas.research import DecisionOut, EvidenceOut


class AgentRunOut(ApiModel):
    """A background agent run (ICP qualification or buying-signal analysis)."""

    id: uuid.UUID
    company_id: uuid.UUID
    workflow_name: str
    status: ExecutionStatus
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    error_details: str | None
    # Set when the run finished and saved its result.
    result_id: uuid.UUID | None = None


class DimensionOut(ApiModel):
    status: DimensionStatus
    model_status: DimensionStatus | None = None
    reasoning: str
    observed_facts: list[str] = []
    inferences: list[str] = []
    evidence_ids: list[uuid.UUID] = []
    rejected_evidence_ids: list[str] = []
    validation_note: str | None = None


class AssessmentSummaryOut(ApiModel):
    id: uuid.UUID
    company_id: uuid.UUID
    qualification_status: QualificationStatus
    icp_score: int | None
    confidence: Confidence | None
    assessed_by: AssessedBy
    assessed_at: datetime
    model_name: str | None
    prompt_version: str | None
    rubric_version: str | None


class AssessmentDetailOut(AssessmentSummaryOut):
    explanation: str
    dimensions: dict[str, DimensionOut]
    supporting_reasons: list[str]
    missing_information: list[str]
    contradictions: list[str]
    recommended_action: str | None
    model_recommendation: QualificationStatus | None
    scoring_details: dict
    validation_issues: list[dict]
    llm_metadata: dict
    execution_id: uuid.UUID | None
    # Kept for compatibility with the Part 3 contract.
    supporting_evidence_ids: list[uuid.UUID]
    evidence: list[EvidenceOut]
    # Reviewer responses to this assessment, oldest first. The assessment itself is never changed.
    reviews: list[DecisionOut]


class QualificationQueueItem(ApiModel):
    company_id: uuid.UUID
    company_name: str
    domain: str
    research_completed: bool
    latest_run_status: ExecutionStatus | None
    latest_run_error: str | None
    assessment: AssessmentSummaryOut | None
    # Latest reviewer decision on that assessment, if any (shown alongside — the AI result is unchanged).
    reviewer_decision: str | None
    reviewer_status: QualificationStatus | None
