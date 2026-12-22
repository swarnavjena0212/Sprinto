"""ORM entities. See docs/DATABASE_SCHEMA.md for the ER diagram and rationale."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Identity,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, enum_check, enum_str, utc_now_column, uuid_pk
from app.models.enums import (
    FeedbackAction,
    FeedbackChannel,
    PreviewStatus,
    RunStatus,
    RunStep,
    MeetingStatus,
    RescheduleStatus,
    QualityScoreStatus,
    LearningDecision,
    PipelineStage,
    ThreadEventKind,
    ThreadStage,
    AssessedBy,
    BatchItemOutcome,
    BatchStatus,
    Confidence,
    ExtractionMethod,
    FieldStatus,
    PageType,
    ResearchStatus,
    RetrievalStatus,
    DecisionType,
    EmailVerificationStatus,
    EvidenceCategory,
    EvidenceKind,
    ExecutionStatus,
    FundingStage,
    QualificationStatus,
    ComplianceStage,
    ContactRecommendation,
    ContactReviewStatus,
    Freshness,
    ProviderStatus,
    ResponsibilityAlignment,
    ResponsibilityBasis,
    RoleRelevance,
    ObservationType,
    SignalCategory,
    SignalStatus,
    SignalStrength,
    SourceStatus,
    SourceType,
    WorkflowStatus,
    OutreachEventType,
    OutreachStatus,
    SendStatus,
)


class Company(TimestampMixin, Base):
    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    website_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    # Normalised (lowercase, no scheme, no www). The UNIQUE constraint is the
    # final guard against duplicates even if two requests race.
    domain: Mapped[str] = mapped_column(String(253), nullable=False, unique=True)
    industry: Mapped[str | None] = mapped_column(String(120))
    business_model: Mapped[str | None] = mapped_column(String(300))
    funding_stage: Mapped[str | None] = enum_str(nullable=True)
    description: Mapped[str | None] = mapped_column(Text)
    # Filled by website research (Part 4) when publicly stated; NULL = not available.
    product_or_service: Mapped[str | None] = mapped_column(String(300))
    target_customers: Mapped[str | None] = mapped_column(String(300))
    geographic_market: Mapped[str | None] = mapped_column(String(200))
    company_size: Mapped[str | None] = mapped_column(String(120))
    discovered_at: Mapped[datetime] = utc_now_column()
    workflow_status: Mapped[str] = enum_str(default=WorkflowStatus.NEW.value)
    research_status: Mapped[str] = enum_str(
        default=ResearchStatus.NOT_STARTED.value, server_default=ResearchStatus.NOT_STARTED.value
    )
    last_researched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # CRM: where the company is in the outreach pipeline, written by the reply agent's update_crm step.
    pipeline_stage: Mapped[str | None] = enum_str(nullable=True)
    pipeline_note: Mapped[str | None] = mapped_column(Text)
    pipeline_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    discovery_sources: Mapped[list["DiscoverySource"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )

    __table_args__ = (
        enum_check(FundingStage, "funding_stage"),
        enum_check(WorkflowStatus, "workflow_status"),
        enum_check(ResearchStatus, "research_status"),
        enum_check(PipelineStage, "pipeline_stage"),
        CheckConstraint("domain = lower(domain)", name="domain_lowercase"),
        Index("ix_companies_workflow_status", "workflow_status"),
        Index("ix_companies_discovered_at", "discovered_at"),
    )


class DiscoverySource(Base):
    """How and where a company was found. One company can have many sources."""

    __tablename__ = "discovery_sources"

    id: Mapped[uuid.UUID] = uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[str] = enum_str()
    source_url: Mapped[str | None] = mapped_column(String(2048))
    # Exactly what the user typed or the CSV contained, before normalisation.
    submitted_url: Mapped[str | None] = mapped_column(String(2048))
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("discovery_batches.id", ondelete="SET NULL")
    )
    discovery_method: Mapped[str] = mapped_column(String(100), nullable=False)
    discovered_at: Mapped[datetime] = utc_now_column()

    company: Mapped[Company] = relationship(back_populates="discovery_sources")

    __table_args__ = (
        enum_check(SourceType, "source_type"),
        Index("ix_discovery_sources_company_id", "company_id"),
        Index("ix_discovery_sources_batch_id", "batch_id"),
    )


class Evidence(Base):
    """A first-class, citable piece of evidence about a company."""

    __tablename__ = "evidence"

    id: Mapped[uuid.UUID] = uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    source_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    page_title: Mapped[str | None] = mapped_column(String(500))
    excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = enum_str()
    # observed_fact = quoted from the page; ai_inference = model reasoning about it.
    kind: Mapped[str] = enum_str(default=EvidenceKind.OBSERVED_FACT.value)
    collected_at: Mapped[datetime] = utc_now_column()
    source_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    reliability_notes: Mapped[str | None] = mapped_column(Text)
    # Part 6 — external sources (job boards, news). Null publication date means "unknown", never guessed.
    source_name: Mapped[str | None] = mapped_column(String(80))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Which run collected it and from which fetched page (retrieval status lives there).
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="SET NULL")
    )
    retrieval_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("page_retrievals.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (
        enum_check(EvidenceCategory, "category"),
        enum_check(EvidenceKind, "kind"),
        Index("ix_evidence_company_collected", "company_id", "collected_at"),
        Index("ix_evidence_execution_id", "execution_id"),
        Index("ix_evidence_retrieval_id", "retrieval_id"),
    )


# Which evidence rows an assessment relied on (many-to-many).
assessment_evidence = Table(
    "assessment_evidence",
    Base.metadata,
    Column(
        "assessment_id",
        UUID(as_uuid=True),
        ForeignKey("icp_assessments.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "evidence_id",
        UUID(as_uuid=True),
        ForeignKey("evidence.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
)


class IcpAssessment(Base):
    """Append-only: a new assessment is a new row; the latest one is current."""

    __tablename__ = "icp_assessments"

    id: Mapped[uuid.UUID] = uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    icp_score: Mapped[int | None] = mapped_column(SmallInteger)
    qualification_status: Mapped[str] = enum_str()
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    missing_information: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    assessed_by: Mapped[str] = enum_str()
    # Scoring methodology version (e.g. "icp-score-v1").
    rubric_version: Mapped[str | None] = mapped_column(String(40))
    assessed_at: Mapped[datetime] = utc_now_column()
    created_at: Mapped[datetime] = utc_now_column()

    # Part 5 — AI qualification detail. Nullable/defaulted so earlier rows stay valid.
    confidence: Mapped[str | None] = enum_str(nullable=True)
    # {dimension: {status, reasoning, evidence_ids, rejected_evidence_ids}}
    dimensions: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    supporting_reasons: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    contradictions: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    recommended_action: Mapped[str | None] = mapped_column(Text)
    # What the model itself recommended, before deterministic rules decided the final status.
    model_recommendation: Mapped[str | None] = enum_str(nullable=True)
    # Weights, per-dimension points, evidence coverage and the rules that fired.
    scoring_details: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    # Evidence references the model returned that failed validation, and why.
    validation_issues: Mapped[list[dict]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    model_name: Mapped[str | None] = mapped_column(String(80))
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    # Latency, token counts, attempts — no prompt or response text.
    llm_metadata: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="SET NULL")
    )

    evidence: Mapped[list[Evidence]] = relationship(secondary=assessment_evidence)

    __table_args__ = (
        enum_check(QualificationStatus, "qualification_status"),
        enum_check(AssessedBy, "assessed_by"),
        enum_check(Confidence, "confidence"),
        enum_check(QualificationStatus, "model_recommendation"),
        Index("ix_icp_assessments_execution_id", "execution_id"),
        CheckConstraint("icp_score IS NULL OR (icp_score BETWEEN 0 AND 100)", name="icp_score_range"),
        Index("ix_icp_assessments_company_assessed", "company_id", "assessed_at"),
    )


signal_evidence = Table(
    "signal_evidence",
    Base.metadata,
    Column("signal_id", UUID(as_uuid=True), ForeignKey("buying_signals.id", ondelete="CASCADE"), primary_key=True),
    Column("evidence_id", UUID(as_uuid=True), ForeignKey("evidence.id", ondelete="RESTRICT"), primary_key=True),
    Index("ix_signal_evidence_evidence_id", "evidence_id"),
)


class BuyingSignal(Base):
    """Buying intent — deliberately separate from ICP fit. Rows are never deleted; human reviews are
    recorded in human_decisions and do not change the AI classification stored here."""

    __tablename__ = "buying_signals"

    id: Mapped[uuid.UUID] = uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = enum_str()
    description: Mapped[str] = mapped_column(Text, nullable=False)
    # Band of signal_score (strong ≥ 70, moderate ≥ 40, else weak).
    strength: Mapped[str] = enum_str()
    # Primary supporting evidence; all of it is in signal_evidence.
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("evidence.id", ondelete="SET NULL")
    )
    detected_at: Mapped[datetime] = utc_now_column()
    created_at: Mapped[datetime] = utc_now_column()

    # ---- Part 6 ----
    status: Mapped[str] = enum_str(default=SignalStatus.NEEDS_REVIEW.value,
                                   server_default=text(f"'{SignalStatus.NEEDS_REVIEW.value}'"))
    observation_type: Mapped[str | None] = enum_str(nullable=True)
    compliance_stage: Mapped[str | None] = enum_str(nullable=True)
    relevance_explanation: Mapped[str | None] = mapped_column(Text)
    uncertainty: Mapped[str | None] = mapped_column(Text)
    contradictions: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    signal_score: Mapped[int | None] = mapped_column(SmallInteger)
    score_components: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    scoring_version: Mapped[str | None] = mapped_column(String(40))
    scored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confidence: Mapped[str | None] = enum_str(nullable=True)
    # Publication date of the source event; NULL = unknown (never invented).
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_date_source: Mapped[str | None] = mapped_column(String(80))
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Freshness when the signal was scored; the API also returns the value as of today.
    freshness: Mapped[str | None] = enum_str(nullable=True)
    source_name: Mapped[str | None] = mapped_column(String(80))
    source_url: Mapped[str | None] = mapped_column(String(2048))
    # Fingerprint of source + event; one row per company and event.
    event_key: Mapped[str | None] = mapped_column(String(64))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    model_name: Mapped[str | None] = mapped_column(String(80))
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="SET NULL")
    )

    evidence: Mapped[list[Evidence]] = relationship(secondary=signal_evidence)

    __table_args__ = (
        enum_check(SignalCategory, "category"),
        enum_check(SignalStrength, "strength"),
        enum_check(SignalStatus, "status"),
        enum_check(ObservationType, "observation_type"),
        enum_check(ComplianceStage, "compliance_stage"),
        enum_check(Confidence, "confidence"),
        enum_check(Freshness, "freshness"),
        CheckConstraint("signal_score IS NULL OR (signal_score BETWEEN 0 AND 100)", name="signal_score_range"),
        UniqueConstraint("company_id", "event_key", name="uq_buying_signals_company_event"),
        Index("ix_buying_signals_company_detected", "company_id", "detected_at"),
        Index("ix_buying_signals_evidence_id", "evidence_id"),
        Index("ix_buying_signals_execution_id", "execution_id"),
        Index("ix_buying_signals_status", "status"),
    )


class SourceRetrieval(Base):
    """One attempt to read one research source during buying-signal analysis — including failures and
    sources that were not attempted because they need an account or licence."""

    __tablename__ = "source_retrievals"

    id: Mapped[uuid.UUID] = uuid_pk()
    execution_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="CASCADE"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    source_name: Mapped[str] = mapped_column(String(80), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2048))
    status: Mapped[str] = enum_str()
    http_status: Mapped[int | None] = mapped_column(SmallInteger)
    failure_reason: Mapped[str | None] = mapped_column(Text)
    items_found: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, server_default=text("0"))
    retrieved_at: Mapped[datetime] = utc_now_column()
    duration_ms: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        enum_check(SourceStatus, "status"),
        Index("ix_source_retrievals_execution_id", "execution_id"),
        Index("ix_source_retrievals_company_retrieved", "company_id", "retrieved_at"),
    )


# Which evidence rows support a contact (name + role quoted from a public source).
contact_evidence = Table(
    "contact_evidence",
    Base.metadata,
    Column("contact_id", UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), primary_key=True),
    Column("evidence_id", UUID(as_uuid=True), ForeignKey("evidence.id", ondelete="RESTRICT"), primary_key=True),
    Index("ix_contact_evidence_evidence_id", "evidence_id"),
)


class Contact(TimestampMixin, Base):
    """A professional at a company, as publicly listed. Business details only — no phone numbers, home
    addresses or personal social profiles. One row per person per company (`person_key`); every sighting is
    kept in `contact_observations`, so earlier titles are never lost. Reviewer verdicts live in
    `human_decisions` and never change the AI evaluation stored here."""

    __tablename__ = "contacts"

    id: Mapped[uuid.UUID] = uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    person_key: Mapped[str] = mapped_column(String(200), nullable=False)  # normalised full name
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    job_title: Mapped[str | None] = mapped_column(String(200))
    department: Mapped[str | None] = mapped_column(String(120))
    profile_url: Mapped[str | None] = mapped_column(String(2048))  # only a URL found on a public page
    # Is this the right person for the stated role? (0–1, evidence quality; independent of email deliverability)
    identity_confidence: Mapped[float | None] = mapped_column(Numeric(3, 2))
    discovered_at: Mapped[datetime] = utc_now_column()
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    still_listed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_outdated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_name: Mapped[str | None] = mapped_column(String(80))
    source_url: Mapped[str | None] = mapped_column(String(2048))

    # ---- evaluation (Part 7, deterministic `contact-score-v1`, optional Gemini interpretation) ----
    role_key: Mapped[str | None] = mapped_column(String(60))
    role_group: Mapped[str | None] = mapped_column(String(60))
    role_relevance: Mapped[str | None] = enum_str(nullable=True)
    role_relevance_score: Mapped[int | None] = mapped_column(Integer)
    responsibility_alignment: Mapped[str | None] = enum_str(nullable=True)
    responsibility_basis: Mapped[str | None] = enum_str(nullable=True)
    responsibilities: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    company_context_score: Mapped[int | None] = mapped_column(Integer)
    evidence_quality_score: Mapped[int | None] = mapped_column(Integer)
    contact_confidence: Mapped[str | None] = enum_str(nullable=True)
    overall_score: Mapped[int | None] = mapped_column(Integer)
    rank: Mapped[int | None] = mapped_column(Integer)
    recommendation: Mapped[str | None] = enum_str(nullable=True)
    selection_reason: Mapped[str | None] = mapped_column(Text)
    uncertainties: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    conflicts: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    score_components: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    scoring_version: Mapped[str | None] = mapped_column(String(40))
    interpretation_status: Mapped[str | None] = mapped_column(String(30))
    model_name: Mapped[str | None] = mapped_column(String(120))
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="SET NULL")
    )

    # ---- email (discovery and verification are separate operations) ----
    email: Mapped[str | None] = mapped_column(String(320))
    email_source: Mapped[str | None] = mapped_column(String(80))  # e.g. hunter_domain_search, company_website
    email_provenance: Mapped[str | None] = mapped_column(String(40))  # provider's own value, e.g. "found"
    email_provider_score: Mapped[int | None] = mapped_column(Integer)
    email_discovered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_discovery_note: Mapped[str | None] = mapped_column(Text)
    email_verification_status: Mapped[str] = enum_str(default=EmailVerificationStatus.NOT_CHECKED.value)
    email_verification_provider: Mapped[str | None] = mapped_column(String(40))
    email_provider_status: Mapped[str | None] = mapped_column(String(40))  # raw provider status, preserved
    email_verification_score: Mapped[int | None] = mapped_column(Integer)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    evidence: Mapped[list[Evidence]] = relationship(secondary=contact_evidence, order_by=Evidence.collected_at)

    __table_args__ = (
        enum_check(EmailVerificationStatus, "email_verification_status"),
        enum_check(RoleRelevance, "role_relevance"),
        enum_check(ResponsibilityAlignment, "responsibility_alignment"),
        enum_check(ResponsibilityBasis, "responsibility_basis"),
        enum_check(Confidence, "contact_confidence"),
        enum_check(ContactRecommendation, "recommendation"),
        CheckConstraint(
            "identity_confidence IS NULL OR (identity_confidence BETWEEN 0 AND 1)",
            name="identity_confidence_range",
        ),
        CheckConstraint("overall_score IS NULL OR overall_score BETWEEN 0 AND 100", name="overall_score_range"),
        CheckConstraint("role_relevance_score IS NULL OR role_relevance_score BETWEEN 0 AND 100",
                        name="role_relevance_score_range"),
        UniqueConstraint("company_id", "person_key", name="uq_contacts_company_person"),
        Index("ix_contacts_company_id", "company_id"),
        Index(
            "uq_contacts_company_email",
            "company_id",
            text("lower(email)"),
            unique=True,
            postgresql_where=text("email IS NOT NULL"),
        ),
    )


class ContactObservation(Base):
    """One sighting of a person in one source during one run — the contact's history. Never updated."""

    __tablename__ = "contact_observations"

    id: Mapped[uuid.UUID] = uuid_pk()
    contact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="SET NULL")
    )
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("evidence.id", ondelete="SET NULL")
    )
    source_name: Mapped[str] = mapped_column(String(80), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2048))
    job_title: Mapped[str | None] = mapped_column(String(200))
    department: Mapped[str | None] = mapped_column(String(120))
    profile_url: Mapped[str | None] = mapped_column(String(2048))
    excerpt: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # null = unknown
    last_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # e.g. provider last_seen_on
    observed_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (
        Index("ix_contact_observations_contact_observed", "contact_id", "observed_at"),
        Index("ix_contact_observations_execution_id", "execution_id"),
    )


class EnrichmentRequest(Base):
    """Every call to an external enrichment provider (Hunter.io): when, what, and the outcome.
    Also the cache that prevents repeated paid calls. The API key is never stored; `result` holds only
    the professional fields the platform uses (no phone numbers or personal social handles)."""

    __tablename__ = "enrichment_requests"

    id: Mapped[uuid.UUID] = uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL")
    )
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="SET NULL")
    )
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    operation: Mapped[str] = mapped_column(String(40), nullable=False)  # domain_search | email_finder | email_verifier
    request_key: Mapped[str] = mapped_column(String(64), nullable=False)  # sha256 of operation + parameters
    status: Mapped[str] = enum_str()
    http_status: Mapped[int | None] = mapped_column(Integer)
    requested_at: Mapped[datetime] = utc_now_column()
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    result: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        enum_check(ProviderStatus, "status"),
        Index("ix_enrichment_requests_lookup", "provider", "operation", "request_key", "requested_at"),
        Index("ix_enrichment_requests_company_id", "company_id"),
    )


class WorkflowExecution(Base):
    __tablename__ = "workflow_executions"

    id: Mapped[uuid.UUID] = uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    workflow_name: Mapped[str] = mapped_column(String(100), nullable=False)
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("discovery_batches.id", ondelete="SET NULL")
    )
    status: Mapped[str] = enum_str(default=ExecutionStatus.QUEUED.value)
    pages_selected: Mapped[int | None] = mapped_column(SmallInteger)
    pages_retrieved: Mapped[int | None] = mapped_column(SmallInteger)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Sanitised message only — never stack traces or credentials.
    error_details: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now_column()
    # Part 6 — run summary for agent workflows (counts, model metadata, summary text). No secrets.
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))

    __table_args__ = (
        enum_check(ExecutionStatus, "status"),
        CheckConstraint(
            "completed_at IS NULL OR started_at IS NULL OR completed_at >= started_at",
            name="completed_after_started",
        ),
        Index("ix_workflow_executions_company_created", "company_id", "created_at"),
        Index("ix_workflow_executions_status", "status"),
        Index("ix_workflow_executions_batch_id", "batch_id"),
        # At most one active ICP qualification per company — enforced by the database, so two
        # simultaneous "qualify" clicks cannot both start a run.
        Index(
            "uq_workflow_executions_active_signal_analysis",
            "company_id",
            unique=True,
            postgresql_where=text(
                "workflow_name = 'buying_signals' AND status IN "
                "('queued', 'fetching_website', 'extracting_information', 'assessing')"
            ),
        ),
        Index(
            "uq_workflow_executions_active_contact_discovery",
            "company_id",
            unique=True,
            postgresql_where=text(
                "workflow_name = 'contact_discovery' AND status IN "
                "('queued', 'fetching_website', 'extracting_information', 'assessing', 'saving_records')"
            ),
        ),
        Index(
            "uq_workflow_executions_active_outreach_drafting",
            "company_id",
            unique=True,
            postgresql_where=text(
                "workflow_name = 'outreach_drafting' AND status IN ('queued', 'assessing', 'saving_records')"
            ),
        ),
        Index(
            "uq_workflow_executions_active_qualification",
            "company_id",
            unique=True,
            postgresql_where=text(
                "workflow_name = 'icp_qualification' AND status IN ('queued', 'assessing')"
            ),
        ),
    )


class HumanDecision(Base):
    """Audit trail. Rows are never updated or deleted (enforced by a DB trigger)."""

    __tablename__ = "human_decisions"

    id: Mapped[uuid.UUID] = uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        # RESTRICT: a company with decisions cannot be hard-deleted, preserving the trail.
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )
    decision_type: Mapped[str] = enum_str()
    previous_status: Mapped[str | None] = enum_str(nullable=True)
    new_status: Mapped[str | None] = enum_str(nullable=True)
    reviewer: Mapped[str] = mapped_column(String(120), nullable=False)
    comments: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime] = utc_now_column()
    # Part 5 — which AI assessment the reviewer responded to, and the reviewer's own ICP verdict.
    # The assessment row itself is never modified by a human decision.
    assessment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("icp_assessments.id", ondelete="RESTRICT")
    )
    qualification_status: Mapped[str | None] = enum_str(nullable=True)
    # Part 6 — which buying signal the reviewer responded to, and the reviewer's own classification.
    signal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("buying_signals.id", ondelete="RESTRICT")
    )
    signal_status: Mapped[str | None] = enum_str(nullable=True)
    # Part 7 — which contact the reviewer responded to, and the reviewer's verdict on that contact.
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="RESTRICT")
    )
    contact_status: Mapped[str | None] = enum_str(nullable=True)

    __table_args__ = (
        enum_check(DecisionType, "decision_type"),
        enum_check(ContactReviewStatus, "contact_status"),
        Index("ix_human_decisions_contact_id", "contact_id"),
        enum_check(QualificationStatus, "qualification_status"),
        enum_check(SignalStatus, "signal_status"),
        Index("ix_human_decisions_signal_id", "signal_id"),
        Index("ix_human_decisions_assessment_id", "assessment_id"),
        enum_check(WorkflowStatus, "previous_status"),
        enum_check(WorkflowStatus, "new_status"),
        Index("ix_human_decisions_company_decided", "company_id", "decided_at"),
    )


class DiscoveryBatch(TimestampMixin, Base):
    """One submission (pasted list or CSV) and its overall progress."""

    __tablename__ = "discovery_batches"

    id: Mapped[uuid.UUID] = uuid_pk()
    source_type: Mapped[str] = enum_str()
    status: Mapped[str] = enum_str(default=BatchStatus.SUBMITTED.value)
    file_name: Mapped[str | None] = mapped_column(String(255))
    submitted_at: Mapped[datetime] = utc_now_column()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    items: Mapped[list["DiscoveryBatchItem"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan", order_by="DiscoveryBatchItem.position"
    )

    __table_args__ = (
        enum_check(SourceType, "source_type"),
        enum_check(BatchStatus, "status"),
        Index("ix_discovery_batches_submitted_at", "submitted_at"),
    )


class DiscoveryBatchItem(Base):
    """Every submitted entry — including blank, invalid and duplicate ones — with its outcome."""

    __tablename__ = "discovery_batch_items"

    id: Mapped[uuid.UUID] = uuid_pk()
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("discovery_batches.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    row_number: Mapped[int | None] = mapped_column(Integer)  # CSV line number, for error reports
    raw_input: Mapped[str] = mapped_column(Text, nullable=False)
    outcome: Mapped[str] = enum_str()
    domain: Mapped[str | None] = mapped_column(String(253))
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL")
    )
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="SET NULL")
    )
    message: Mapped[str] = mapped_column(String(300), nullable=False, default="")

    batch: Mapped[DiscoveryBatch] = relationship(back_populates="items")

    __table_args__ = (
        enum_check(BatchItemOutcome, "outcome"),
        UniqueConstraint("batch_id", "position", name="uq_discovery_batch_items_batch_position"),
        Index("ix_discovery_batch_items_company_id", "company_id"),
        Index("ix_discovery_batch_items_execution_id", "execution_id"),
    )


class PageRetrieval(Base):
    """One attempt to fetch one page — successful or not."""

    __tablename__ = "page_retrievals"

    id: Mapped[uuid.UUID] = uuid_pk()
    execution_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="CASCADE"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    final_url: Mapped[str | None] = mapped_column(String(2048))
    page_type: Mapped[str] = enum_str()
    status: Mapped[str] = enum_str()
    http_status: Mapped[int | None] = mapped_column(SmallInteger)
    failure_reason: Mapped[str | None] = mapped_column(String(500))
    title: Mapped[str | None] = mapped_column(String(500))
    meta_description: Mapped[str | None] = mapped_column(Text)
    # Readable text (scripts, navigation and boilerplate removed), capped in size.
    readable_text: Mapped[str | None] = mapped_column(Text)
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    retrieved_at: Mapped[datetime] = utc_now_column()
    duration_ms: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        enum_check(PageType, "page_type"),
        enum_check(RetrievalStatus, "status"),
        Index("ix_page_retrievals_execution_id", "execution_id"),
        Index("ix_page_retrievals_company_retrieved", "company_id", "retrieved_at"),
    )


class CompanyFieldExtraction(Base):
    """Provenance for each extracted company field, per run — including 'not available'."""

    __tablename__ = "company_field_extractions"

    id: Mapped[uuid.UUID] = uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="CASCADE"), nullable=False
    )
    field: Mapped[str] = mapped_column(String(40), nullable=False)
    value: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = enum_str()
    method: Mapped[str] = enum_str()
    confidence: Mapped[str | None] = enum_str(nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(2048))
    excerpt: Mapped[str | None] = mapped_column(Text)
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("evidence.id", ondelete="SET NULL")
    )
    extracted_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (
        enum_check(FieldStatus, "status"),
        enum_check(ExtractionMethod, "method"),
        enum_check(Confidence, "confidence"),
        CheckConstraint("(status = 'not_available') = (value IS NULL)", name="value_matches_status"),
        UniqueConstraint("execution_id", "field", name="uq_company_field_extractions_execution_field"),
        Index("ix_company_field_extractions_company_id", "company_id"),
        Index("ix_company_field_extractions_evidence_id", "evidence_id"),
    )


# ============================================================================ Part 8 — outreach review


class OutreachDraft(TimestampMixin, Base):
    """One AI-generated first email. The original_* columns are written once and never changed (a database
    trigger rejects any update to them); human edits live in outreach_draft_versions."""

    __tablename__ = "outreach_drafts"

    id: Mapped[uuid.UUID] = uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )
    contact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="RESTRICT"), nullable=False
    )
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="SET NULL")
    )
    # Recipient snapshot at generation time: the draft is addressed to this person even if the contact changes.
    recipient_name: Mapped[str] = mapped_column(String(200), nullable=False)
    recipient_title: Mapped[str | None] = mapped_column(String(300))
    recipient_email: Mapped[str | None] = mapped_column(String(320))
    recipient_email_status: Mapped[str | None] = enum_str(nullable=True)
    # The immutable AI original.
    original_subject: Mapped[str] = mapped_column(String(300), nullable=False)
    original_body: Mapped[str] = mapped_column(Text, nullable=False)
    generated_at: Mapped[datetime] = utc_now_column()
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False)
    # Evidence the model cited (validated against what it was given), usage, validation notes. No secrets.
    generation_details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    # What the Growth Lead asked Gemini to do differently for this draft (optional; part of the original).
    instructions: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = enum_str(default=OutreachStatus.AWAITING_REVIEW.value)
    # The version approved for sending (NULL with status ready_to_send = the unedited original was approved).
    approved_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_draft_versions.id", ondelete="RESTRICT", use_alter=True,
                                       name="fk_outreach_drafts_approved_version")
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[str | None] = mapped_column(String(120))

    __table_args__ = (
        enum_check(OutreachStatus, "status"),
        enum_check(EmailVerificationStatus, "recipient_email_status"),
        CheckConstraint("length(btrim(original_subject)) > 0 AND length(btrim(original_body)) > 0",
                        name="original_not_blank"),
        Index("ix_outreach_drafts_company_id", "company_id"),
        Index("ix_outreach_drafts_contact_id", "contact_id"),
        Index("ix_outreach_drafts_status_created", "status", "created_at"),
        Index("ix_outreach_drafts_execution_id", "execution_id"),
        Index("ix_outreach_drafts_approved_version_id", "approved_version_id"),
    )


class OutreachDraftVersion(Base):
    """A human-edited version (append-only). version_number starts at 1; the AI original is version 0 and is
    stored on the draft itself."""

    __tablename__ = "outreach_draft_versions"

    id: Mapped[uuid.UUID] = uuid_pk()
    draft_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_drafts.id", ondelete="RESTRICT"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    edited_by: Mapped[str] = mapped_column(String(120), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (
        CheckConstraint("version_number >= 1", name="version_number_positive"),
        CheckConstraint("length(btrim(subject)) > 0 AND length(btrim(body)) > 0", name="not_blank"),
        UniqueConstraint("draft_id", "version_number", name="uq_outreach_draft_versions_draft_number"),
    )


class DisagreementScore(Base):
    """Deterministic disagreement between the AI original and one human version (append-only). The method
    version, weights and every intermediate measurement are stored with the score, so a later change to the
    method never rewrites a historical result."""

    __tablename__ = "disagreement_scores"

    id: Mapped[uuid.UUID] = uuid_pk()
    draft_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_drafts.id", ondelete="RESTRICT"), nullable=False
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_draft_versions.id", ondelete="RESTRICT"), nullable=False
    )
    score: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    level: Mapped[str] = mapped_column(String(40), nullable=False)
    methodology_version: Mapped[str] = mapped_column(String(40), nullable=False)
    weights: Mapped[dict] = mapped_column(JSONB, nullable=False)
    breakdown: Mapped[dict] = mapped_column(JSONB, nullable=False)
    computed_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (
        CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
        UniqueConstraint("version_id", "methodology_version", name="uq_disagreement_scores_version_method"),
        Index("ix_disagreement_scores_draft_id", "draft_id"),
    )


class OutreachSend(Base):
    """Every send attempt, with the exact text that was (or was not) delivered (append-only)."""

    __tablename__ = "outreach_sends"

    id: Mapped[uuid.UUID] = uuid_pk()
    draft_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_drafts.id", ondelete="RESTRICT"), nullable=False
    )
    version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_draft_versions.id", ondelete="RESTRICT")
    )
    to_email: Mapped[str] = mapped_column(String(320), nullable=False)
    from_email: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = enum_str()
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    message_id: Mapped[str | None] = mapped_column(String(300))
    error: Mapped[str | None] = mapped_column(Text)  # sanitised; never credentials
    sent_by: Mapped[str] = mapped_column(String(120), nullable=False)
    # True when delivered to one of the team's own test addresses instead of the prospect.
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    attempted_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (
        enum_check(SendStatus, "status"),
        # A draft reaches the prospect at most once, enforced by the database. Test sends (review rounds to
        # the team's own address) are limited by the service instead.
        Index("uq_outreach_sends_one_sent_per_draft", "draft_id", unique=True,
              postgresql_where=text("status = 'sent' AND NOT is_test")),
        Index("ix_outreach_sends_draft_id", "draft_id"),
        Index("ix_outreach_sends_version_id", "version_id"),
    )


class OutreachEvent(Base):
    """Append-only history of everything that happened to a draft."""

    __tablename__ = "outreach_events"

    id: Mapped[uuid.UUID] = uuid_pk()
    # Insertion order: several events can share one transaction timestamp.
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), nullable=False, unique=True)
    draft_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_drafts.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[str] = enum_str()
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    from_status: Mapped[str | None] = enum_str(nullable=True)
    to_status: Mapped[str | None] = enum_str(nullable=True)
    version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_draft_versions.id", ondelete="RESTRICT")
    )
    send_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_sends.id", ondelete="RESTRICT")
    )
    comment: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (
        enum_check(OutreachEventType, "event_type"),
        CheckConstraint(
            "from_status IS NULL OR from_status IN ('awaiting_review', 'in_review', 'edited', 'ready_to_send', "
            "'sent', 'failed', 'rejected')", name="from_status_valid"),
        CheckConstraint(
            "to_status IS NULL OR to_status IN ('awaiting_review', 'in_review', 'edited', 'ready_to_send', "
            "'sent', 'failed', 'rejected')", name="to_status_valid"),
        Index("ix_outreach_events_draft_created", "draft_id", "created_at"),
        Index("ix_outreach_events_version_id", "version_id"),
        Index("ix_outreach_events_send_id", "send_id"),
    )


class EmailQualityScore(Base):
    """Quality of a sent email against a fixed rubric (append-only). Gemini grades the judgement criteria;
    length is measured. A failed grading is stored as `failed` with the reason, never as a made-up score."""

    __tablename__ = "email_quality_scores"

    id: Mapped[uuid.UUID] = uuid_pk()
    draft_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_drafts.id", ondelete="RESTRICT"), nullable=False
    )
    send_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_sends.id", ondelete="RESTRICT"), nullable=False
    )
    rubric_version: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = enum_str()
    score: Mapped[int | None] = mapped_column(Integer)
    criteria: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    # What was scored, frozen with the score: {before: {subject, body}, after: {subject, body},
    # changes: {subject: [op], body: [op]}, summary: {...}}. Ops come from diff.word_diff.
    comparison: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    provider: Mapped[str | None] = mapped_column(String(40))
    model_name: Mapped[str | None] = mapped_column(String(120))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (
        enum_check(QualityScoreStatus, "status"),
        CheckConstraint("score IS NULL OR score BETWEEN 0 AND 100", name="score_range"),
        CheckConstraint("(status = 'scored') = (score IS NOT NULL)", name="score_iff_scored"),
        UniqueConstraint("send_id", "rubric_version", name="uq_email_quality_scores_send_rubric"),
        Index("ix_email_quality_scores_draft_id", "draft_id"),
    )


class OutreachLearning(Base):
    """Feedback loop, Store stage: one captured before/after pair per decision on a draft (append-only).

    Written when a draft is sent (each review round) or rejected. `icp` is a snapshot of the company and
    recipient at capture time, so a later profile change never alters what a learning was about. `changes` is
    the Capture stage's output: which parts of the email (hook, angle, CTA, subject, length) the Growth Lead
    changed, with the text before and after."""

    __tablename__ = "outreach_learnings"

    id: Mapped[uuid.UUID] = uuid_pk()
    draft_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_drafts.id", ondelete="RESTRICT"), nullable=False
    )
    send_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_sends.id", ondelete="RESTRICT")
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )
    decision: Mapped[str] = enum_str()
    # Signal stage: 0 = sent exactly as Gemini wrote it, 100 = rejected or fully rewritten.
    delta_score: Mapped[int] = mapped_column(Integer, nullable=False)
    icp: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    before: Mapped[dict] = mapped_column(JSONB, nullable=False)  # {subject, body}: Gemini's draft
    # {subject, body} that was sent; SQL NULL when rejected (none_as_null: otherwise None is stored as JSON 'null'
    # and the after_iff_sent check fails).
    after: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    changes: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    reason: Mapped[str | None] = mapped_column(Text)  # rejection reason
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    method_version: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (
        enum_check(LearningDecision, "decision"),
        CheckConstraint("delta_score BETWEEN 0 AND 100", name="delta_range"),
        CheckConstraint("(decision = 'rejected') = (after IS NULL)", name="after_iff_sent"),
        CheckConstraint("(decision = 'rejected') = (send_id IS NULL)", name="send_iff_sent"),
        Index("uq_outreach_learnings_send", "send_id", unique=True, postgresql_where=text("send_id IS NOT NULL")),
        Index("ix_outreach_learnings_draft_id", "draft_id"),
        Index("ix_outreach_learnings_created_at", "created_at"),
    )


class StyleGuide(Base):
    """The Growth Lead's writing style as a few plain rules, learned from their changes. The newest row is in use; the
    older ones show how it developed. `learning_id` is the last decision it was learned from."""

    __tablename__ = "style_guides"

    id: Mapped[uuid.UUID] = uuid_pk()
    rules: Mapped[list] = mapped_column(JSONB, nullable=False)
    learned_from: Mapped[int] = mapped_column(Integer, nullable=False)  # how many emails had been decided by then
    learning_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_learnings.id", ondelete="RESTRICT"), nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (Index("ix_style_guides_learning_id", "learning_id"),)


class OutreachThread(TimestampMixin, Base):
    """One prospect conversation after a cold email is sent: the reply agent's state machine.

    Sequence 1 (send and wait) runs for every sent email; Sequence 2 (schedule the call) only after an
    "interested" reply. Replies reach Resend at r-<reply_token>@AGENT_REPLY_DOMAIN, which maps them back here."""

    __tablename__ = "outreach_threads"

    id: Mapped[uuid.UUID] = uuid_pk()
    draft_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_drafts.id", ondelete="RESTRICT"), nullable=False
    )
    send_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_sends.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL")
    )
    prospect_name: Mapped[str] = mapped_column(String(200), nullable=False)
    prospect_email: Mapped[str] = mapped_column(String(320), nullable=False)  # where replies come from
    reply_token: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    reply_to: Mapped[str | None] = mapped_column(String(320))  # null when no receiving domain was set
    subject: Mapped[str] = mapped_column(String(300), nullable=False)  # of the cold email, for "Re:"
    last_message_id: Mapped[str | None] = mapped_column(String(300))  # for In-Reply-To threading
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    stage: Mapped[str] = enum_str()
    # The agent's state object (app/agent/state.py): the one place every step reads before acting and writes
    # back after. reply_status, calendar_checked, times_proposed, reply_round, meeting_status, crm_logged, ...
    state: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    waiting_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # follow-up deadline
    meeting_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("meetings.id", ondelete="RESTRICT")
    )
    outcome_note: Mapped[str | None] = mapped_column(Text)
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    # The last CRM stage this conversation wrote, and what Zoho has of it (app/agent/zoho.py). Zoho is behind while
    # zoho_synced_at is NULL or earlier than crm_changed_at.
    crm_stage: Mapped[str | None] = enum_str(nullable=True)
    crm_note: Mapped[str | None] = mapped_column(Text)
    crm_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    zoho_lead_id: Mapped[str | None] = mapped_column(String(40))
    zoho_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    zoho_error: Mapped[str | None] = mapped_column(Text)
    zoho_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))

    __table_args__ = (
        enum_check(ThreadStage, "stage"),
        enum_check(PipelineStage, "crm_stage"),
        CheckConstraint("sequence IN (1, 2)", name="sequence_valid"),
        CheckConstraint("stage <> 'booked' OR meeting_id IS NOT NULL", name="booked_has_meeting"),
        Index("ix_outreach_threads_stage", "stage"),
        Index("ix_outreach_threads_draft_id", "draft_id"),
        Index("ix_outreach_threads_prospect_email", "prospect_email"),
    )


class ThreadEvent(Base):
    """Everything the agent saw and did in a conversation, in order (append-only). An inbound email is stored
    once (unique Resend id), so polling the inbox again never processes it twice."""

    __tablename__ = "thread_events"

    id: Mapped[uuid.UUID] = uuid_pk()
    thread_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_threads.id", ondelete="RESTRICT"), nullable=False
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), nullable=False)
    kind: Mapped[str] = enum_str()
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    inbound_email_id: Mapped[str | None] = mapped_column(String(120))
    actor: Mapped[str] = mapped_column(String(120), nullable=False, default="agent")
    created_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (
        enum_check(ThreadEventKind, "kind"),
        Index("uq_thread_events_inbound_email", "inbound_email_id", unique=True,
              postgresql_where=text("inbound_email_id IS NOT NULL")),
        Index("ix_thread_events_thread_seq", "thread_id", "seq"),
    )


class Meeting(TimestampMixin, Base):
    """A meeting the Growth Lead booked with a person. `original_start` is the time first booked and never
    changes (a database trigger rejects updates); `current_start` is the time now in force."""

    __tablename__ = "meetings"

    id: Mapped[uuid.UUID] = uuid_pk()
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT")
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL")
    )
    person_name: Mapped[str] = mapped_column(String(200), nullable=False)
    person_email: Mapped[str] = mapped_column(String(320), nullable=False)
    person_title: Mapped[str | None] = mapped_column(String(300))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    original_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    status: Mapped[str] = enum_str(default=MeetingStatus.SCHEDULED.value)
    booked_by: Mapped[str] = mapped_column(String(120), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    # When Gmail was last searched for this person's replies.
    replies_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        enum_check(MeetingStatus, "status"),
        CheckConstraint("duration_minutes BETWEEN 5 AND 600", name="duration_range"),
        CheckConstraint("length(btrim(person_name)) > 0 AND position('@' in person_email) > 1",
                        name="person_present"),
        Index("ix_meetings_current_start", "current_start"),
        Index("ix_meetings_company_id", "company_id"),
        Index("ix_meetings_contact_id", "contact_id"),
    )


class PipelineRun(TimestampMixin, Base):
    """One automatic run: find companies, read their websites, check fit, keep the best few, draft their emails.

    Each step skips what is already done, so a run cut short by a restart continues where it stopped."""

    __tablename__ = "pipeline_runs"

    id: Mapped[uuid.UUID] = uuid_pk()
    status: Mapped[str] = enum_str()
    step: Mapped[str] = enum_str()
    source: Mapped[str] = enum_str(server_default="hunter")
    company_ids: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    # [{company_id, draft_id}] in ICP order
    shortlist: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    notes: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    error: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        enum_check(RunStatus, "status"),
        enum_check(RunStep, "step"),
        Index("uq_pipeline_runs_one_running", "status", unique=True, postgresql_where=text("status = 'running'")),
    )


class DraftPreview(Base):
    """A draft emailed to the Growth Lead for review. Their reply to it (r-<reply_token>@...) changes or approves
    the draft. This is not a send: nothing here goes to a company."""

    __tablename__ = "draft_previews"

    id: Mapped[uuid.UUID] = uuid_pk()
    draft_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_drafts.id", ondelete="RESTRICT"), nullable=False
    )
    version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_draft_versions.id", ondelete="RESTRICT")
    )
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    reply_token: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    to_email: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str] = mapped_column(String(400), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = enum_str()
    error: Mapped[str | None] = mapped_column(Text)
    message_id: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (
        enum_check(PreviewStatus, "status"),
        Index("ix_draft_previews_draft_id", "draft_id"),
        Index("ix_draft_previews_version_id", "version_id"),
    )


class DraftFeedback(Base):
    """What the Growth Lead said about a draft (by email or on the website) and what was done about it."""

    __tablename__ = "draft_feedback"

    id: Mapped[uuid.UUID] = uuid_pk()
    draft_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_drafts.id", ondelete="RESTRICT"), nullable=False
    )
    inbound_email_id: Mapped[str | None] = mapped_column(String(120), unique=True)  # each reply is used once
    channel: Mapped[str] = enum_str()
    message: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = enum_str()
    result: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (
        enum_check(FeedbackChannel, "channel"),
        enum_check(FeedbackAction, "action"),
        Index("ix_draft_feedback_draft_id", "draft_id"),
    )


class MeetingReschedule(Base):
    """One client email read for a meeting, with what Gemini found in it. A time change is only applied when
    the Growth Lead accepts it; the email excerpt is kept as the reason."""

    __tablename__ = "meeting_reschedules"

    id: Mapped[uuid.UUID] = uuid_pk()
    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("meetings.id", ondelete="RESTRICT"), nullable=False
    )
    gmail_message_id: Mapped[str] = mapped_column(String(120), nullable=False)
    email_from: Mapped[str] = mapped_column(String(320), nullable=False)
    email_subject: Mapped[str | None] = mapped_column(String(500))
    email_received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # The sentence(s) of the email Gemini relied on, quoted from the email.
    email_excerpt: Mapped[str | None] = mapped_column(Text)
    requested_delay_minutes: Mapped[int | None] = mapped_column(Integer)
    time_before: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    proposed_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = enum_str()
    explanation: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    decided_by: Mapped[str | None] = mapped_column(String(120))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = utc_now_column()

    __table_args__ = (
        enum_check(RescheduleStatus, "status"),
        UniqueConstraint("meeting_id", "gmail_message_id", name="uq_meeting_reschedules_message"),
        CheckConstraint("(status = 'no_request') = (proposed_start IS NULL)", name="proposal_iff_request"),
        CheckConstraint("requested_delay_minutes IS NULL OR requested_delay_minutes BETWEEN -1440 AND 1440 "
                        "AND requested_delay_minutes <> 0", name="delay_range"),
        Index("ix_meeting_reschedules_meeting_id", "meeting_id"),
    )
