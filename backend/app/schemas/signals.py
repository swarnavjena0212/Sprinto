"""API schemas for buying-signal intelligence (Part 6)."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.models.enums import (
    ComplianceStage,
    Confidence,
    Freshness,
    ObservationType,
    SignalCategory,
    SignalStatus,
    SignalStrength,
    SourceStatus,
)
from app.schemas.common import ApiModel
from app.schemas.qualification import AgentRunOut
from app.schemas.research import DecisionOut, EvidenceOut


class SignalOut(ApiModel):
    id: uuid.UUID
    company_id: uuid.UUID
    category: SignalCategory
    description: str
    # AI classification, as produced. Never changed by a reviewer.
    status: SignalStatus
    observation_type: ObservationType | None
    compliance_stage: ComplianceStage | None
    relevance_explanation: str | None
    uncertainty: str | None
    contradictions: list[str]
    # Indicator of observed signal strength (0–100), not a purchase probability. Null for rejected candidates.
    signal_score: int | None
    strength: SignalStrength
    score_components: dict
    scoring_version: str | None
    scored_at: datetime | None
    confidence: Confidence | None
    published_at: datetime | None  # null = publication date unknown
    published_date_source: str | None
    retrieved_at: datetime | None
    freshness_at_detection: Freshness | None
    freshness: Freshness  # as of today, from the same thresholds
    source_name: str | None
    source_url: str | None
    model_name: str | None
    prompt_version: str | None
    execution_id: uuid.UUID | None
    detected_at: datetime
    last_seen_at: datetime | None
    evidence_id: uuid.UUID | None
    evidence_ids: list[uuid.UUID]
    # Latest reviewer decision, if any; `effective_status` is the reviewer's classification when present.
    review: DecisionOut | None
    effective_status: SignalStatus


class SignalDetailOut(SignalOut):
    evidence: list[EvidenceOut]
    reviews: list[DecisionOut]


class SourceRetrievalOut(ApiModel):
    source_name: str
    source_url: str | None
    status: SourceStatus
    http_status: int | None
    failure_reason: str | None
    items_found: int
    retrieved_at: datetime
    duration_ms: int | None


class SignalRunOut(AgentRunOut):
    details: dict
    sources: list[SourceRetrievalOut]


class CompanySignalSummary(ApiModel):
    company_id: uuid.UUID
    company_name: str
    domain: str
    signals: int
    fresh_signals: int
    strongest_score: int | None
    latest_published_at: datetime | None
    needs_review: int
    # Shown side by side, never combined.
    icp_status: str | None
    icp_score: int | None


class SignalsOverviewOut(ApiModel):
    total_signals: int
    fresh_signals: int
    high_strength_signals: int
    signals_requiring_review: int
    companies_with_recent_activity: int
    companies_analysed: int
    by_category: dict[str, int]
    companies: list[CompanySignalSummary]
    recent_signals: list[SignalOut]
