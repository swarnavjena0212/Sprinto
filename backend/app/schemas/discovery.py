import uuid
from datetime import datetime

from pydantic import Field

from app.models.enums import (
    BatchItemOutcome,
    BatchStatus,
    Confidence,
    ExecutionStatus,
    ExtractionMethod,
    FieldStatus,
    PageType,
    ResearchStatus,
    RetrievalStatus,
    SourceType,
)
from app.schemas.common import ApiModel

# Kept for backwards compatibility with Part 3 clients.
EntryOutcome = BatchItemOutcome


class DiscoverySubmission(ApiModel):
    websites: list[str] = Field(min_length=1, description="Raw website strings as entered by the user.")
    source_type: SourceType = SourceType.MANUAL_SUBMISSION


class DiscoveryEntryResult(ApiModel):
    position: int
    row_number: int | None = None
    input: str
    outcome: BatchItemOutcome
    domain: str | None = None
    company_id: uuid.UUID | None = None
    execution_id: uuid.UUID | None = None
    message: str


class DiscoverySummary(ApiModel):
    received: int
    created: int
    requeued: int
    already_exists: int
    duplicate_in_batch: int
    invalid: int
    blank: int


class DiscoverySubmissionResult(ApiModel):
    batch_id: uuid.UUID
    status: BatchStatus
    summary: DiscoverySummary
    results: list[DiscoveryEntryResult]
    note: str = (
        "New companies were recorded and queued for website research. Poll GET /discovery/{batch_id} for progress."
    )


class CompanyProgress(ApiModel):
    execution_id: uuid.UUID
    company_id: uuid.UUID
    domain: str
    name: str
    status: ExecutionStatus
    research_status: ResearchStatus
    started_at: datetime | None
    completed_at: datetime | None
    pages_selected: int | None
    pages_retrieved: int | None
    error_details: str | None


class BatchCounts(ApiModel):
    total: int
    queued: int
    in_progress: int
    completed: int
    partially_completed: int
    failed: int


class BatchStatusOut(ApiModel):
    id: uuid.UUID
    status: BatchStatus
    source_type: SourceType
    file_name: str | None
    submitted_at: datetime
    completed_at: datetime | None
    summary: DiscoverySummary
    counts: BatchCounts
    companies: list[CompanyProgress]


class BatchListItem(ApiModel):
    id: uuid.UUID
    status: BatchStatus
    source_type: SourceType
    file_name: str | None
    submitted_at: datetime
    completed_at: datetime | None
    received: int


class BatchResultItem(DiscoveryEntryResult):
    company_name: str | None = None
    execution_status: ExecutionStatus | None = None
    research_status: ResearchStatus | None = None
    unavailable_fields: list[str] = []
    error_details: str | None = None


class BatchResultsOut(ApiModel):
    batch_id: uuid.UUID
    status: BatchStatus
    summary: DiscoverySummary
    items: list[BatchResultItem]


class PageRetrievalOut(ApiModel):
    id: uuid.UUID
    url: str
    final_url: str | None
    page_type: PageType
    status: RetrievalStatus
    http_status: int | None
    failure_reason: str | None
    title: str | None
    retrieved_at: datetime
    duration_ms: int | None
    text_length: int


class FieldExtractionOut(ApiModel):
    field: str
    value: str | None
    status: FieldStatus
    method: ExtractionMethod
    confidence: Confidence | None
    source_url: str | None
    excerpt: str | None
    evidence_id: uuid.UUID | None


class CompanyResearchOut(ApiModel):
    company_id: uuid.UUID
    research_status: ResearchStatus
    execution: CompanyProgress | None
    pages: list[PageRetrievalOut]
    fields: list[FieldExtractionOut]
    unavailable_fields: list[str]
