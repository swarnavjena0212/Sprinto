"""Read models for evidence, assessments, signals and the decision audit trail."""

import uuid
from datetime import datetime

from pydantic import Field

from app.models.enums import (
    AssessedBy,
    ContactReviewStatus,
    DecisionType,
    EvidenceCategory,
    EvidenceKind,
    QualificationStatus,
    SignalCategory,
    SignalStatus,
    SignalStrength,
    WorkflowStatus,
)
from app.schemas.common import ApiModel


class EvidenceOut(ApiModel):
    id: uuid.UUID
    company_id: uuid.UUID
    source_url: str
    page_title: str | None
    excerpt: str
    category: EvidenceCategory
    kind: EvidenceKind
    collected_at: datetime
    source_available: bool
    reliability_notes: str | None
    execution_id: uuid.UUID | None = None
    retrieval_id: uuid.UUID | None = None
    source_name: str | None = None
    # Publication date of the source; null = unknown.
    published_at: datetime | None = None


class AssessmentOut(ApiModel):
    id: uuid.UUID
    company_id: uuid.UUID
    icp_score: int | None
    qualification_status: QualificationStatus
    explanation: str
    supporting_evidence_ids: list[uuid.UUID]
    missing_information: list[str]
    assessed_by: AssessedBy
    rubric_version: str | None
    assessed_at: datetime


class SignalOut(ApiModel):
    id: uuid.UUID
    company_id: uuid.UUID
    category: SignalCategory
    description: str
    strength: SignalStrength
    evidence_id: uuid.UUID | None
    detected_at: datetime


class DecisionCreate(ApiModel):
    decision_type: DecisionType
    new_status: WorkflowStatus | None = None
    reviewer: str = Field(min_length=1, max_length=120)
    comments: str | None = Field(default=None, max_length=5000)
    # Part 5: required for accept_recommendation / qualification_override / mark_for_review.
    assessment_id: uuid.UUID | None = None
    # Part 5: the reviewer's own verdict; required for qualification_override.
    qualification_status: QualificationStatus | None = None
    # Part 6: required for confirm_signal / reject_signal / mark_signal_for_review.
    signal_id: uuid.UUID | None = None
    # Part 7: required for approve_contact / select_contact / reject_contact.
    contact_id: uuid.UUID | None = None


class DecisionOut(ApiModel):
    id: uuid.UUID
    company_id: uuid.UUID
    decision_type: DecisionType
    previous_status: WorkflowStatus | None
    new_status: WorkflowStatus | None
    reviewer: str
    comments: str | None
    decided_at: datetime
    assessment_id: uuid.UUID | None = None
    qualification_status: QualificationStatus | None = None
    signal_id: uuid.UUID | None = None
    signal_status: SignalStatus | None = None
    contact_id: uuid.UUID | None = None
    contact_status: ContactReviewStatus | None = None
