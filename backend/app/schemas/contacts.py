"""API schemas for decision-maker discovery and contact intelligence (Part 7)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from app.models.enums import (
    Confidence,
    ContactRecommendation,
    ContactReviewStatus,
    EmailVerificationStatus,
    ResponsibilityAlignment,
    ResponsibilityBasis,
    RoleRelevance,
)
from app.schemas.common import ApiModel
from app.schemas.research import DecisionOut, EvidenceOut
from app.schemas.signals import SignalRunOut


class ResponsibilityOut(ApiModel):
    statement: str
    evidence_ids: list[uuid.UUID]
    # stated = a source says so; context = inferred from company context.
    basis: str


class ContactOut(ApiModel):
    id: uuid.UUID
    company_id: uuid.UUID
    company_name: str | None = None
    full_name: str
    job_title: str | None
    department: str | None
    profile_url: str | None
    source_name: str | None
    source_url: str | None
    discovered_at: datetime
    last_seen_at: datetime | None
    still_listed: bool
    is_outdated: bool
    # Evaluation (AI/rules output, never changed by a reviewer)
    role_key: str | None
    role_group: str | None
    role_relevance: RoleRelevance | None
    role_relevance_score: int | None
    responsibility_alignment: ResponsibilityAlignment | None
    responsibility_basis: ResponsibilityBasis | None
    responsibilities: list[ResponsibilityOut]
    company_context_score: int | None
    evidence_quality_score: int | None
    contact_confidence: Confidence | None
    overall_score: int | None
    rank: int | None
    recommendation: ContactRecommendation | None
    selection_reason: str | None
    uncertainties: list[str]
    conflicts: list[str]
    score_components: dict
    scoring_version: str | None
    interpretation_status: str | None
    model_name: str | None
    prompt_version: str | None
    evaluated_at: datetime | None
    # Email — discovery and verification are separate; status comes only from a verification provider.
    email: str | None
    email_source: str | None
    email_provenance: str | None
    email_provider_score: int | None
    email_discovered_at: datetime | None
    email_discovery_note: str | None
    email_verification_status: EmailVerificationStatus
    email_verification_provider: str | None
    email_provider_status: str | None
    email_verification_score: int | None
    email_verified_at: datetime | None
    evidence_ids: list[uuid.UUID]
    # The reviewer's latest verdict on this person (approved / selected / rejected), if any.
    review_status: ContactReviewStatus | None = None
    review: DecisionOut | None = None


class ObservationOut(ApiModel):
    id: uuid.UUID
    source_name: str
    source_url: str | None
    job_title: str | None
    department: str | None
    profile_url: str | None
    excerpt: str | None
    published_at: datetime | None
    last_confirmed_at: datetime | None
    observed_at: datetime
    evidence_id: uuid.UUID | None
    execution_id: uuid.UUID | None


class EnrichmentRequestOut(ApiModel):
    id: uuid.UUID
    provider: str
    operation: str
    status: str
    http_status: int | None
    requested_at: datetime
    duration_ms: int | None
    error: str | None


class ContactDetailOut(ContactOut):
    evidence: list[EvidenceOut]
    observations: list[ObservationOut] = Field(description="Every sighting, oldest first — the contact's history.")
    reviews: list[DecisionOut]
    enrichment_requests: list[EnrichmentRequestOut]


class RecommendedContact(ApiModel):
    contact_id: uuid.UUID
    full_name: str
    job_title: str | None
    department: str | None
    profile_url: str | None
    role_relevance: RoleRelevance | None
    responsibility_alignment: ResponsibilityAlignment | None
    responsibility_basis: ResponsibilityBasis | None
    responsibilities: list[ResponsibilityOut]
    confidence: Confidence | None
    overall_score: int | None
    selection_reason: str | None
    uncertainties: list[str]
    supporting_evidence_ids: list[uuid.UUID]
    email: str | None
    email_verification_status: EmailVerificationStatus
    review_status: ContactReviewStatus | None = None


class RecommendationOut(ApiModel):
    company_id: uuid.UUID
    # The reviewer's choice if they made one, otherwise the AI/rules recommendation (unless the reviewer rejected it).
    recommended_contact: RecommendedContact | None
    recommended_by: str = Field(description="reviewer | ranking | none")
    ai_recommended_contact: RecommendedContact | None
    other_candidates: list[RecommendedContact]
    contact_discovery_status: str = Field(
        description="not_started | running | completed | partially_completed | failed | no_contacts_found | "
                    "marked_incomplete")
    missing_information: list[str]
    departments: list[dict]
    interpretation: dict
    summary: str | None
    run: SignalRunOut | None


class ContactsOverviewItem(ApiModel):
    company_id: uuid.UUID
    company_name: str
    domain: str
    contacts: int
    recommended_contact: str | None
    recommended_title: str | None
    recommended_by: str
    verified_emails: int
    needs_review: int
    discovery_status: str


class ContactsOverviewOut(ApiModel):
    contacts_discovered: int
    companies_with_contacts: int
    verified_emails: int
    contacts_requiring_review: int
    companies: list[ContactsOverviewItem]


class VerifyEmailIn(ApiModel):
    force: bool = Field(default=False, description="Call the provider even if a recent result is cached.")
