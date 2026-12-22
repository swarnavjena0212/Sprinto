"""Discovery submissions: validate → normalise → de-duplicate → record → queue research.

Every entry is kept as a batch item with its outcome, so nothing is silently
dropped. Research itself runs in app.discovery.research.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.discovery.research import WORKFLOW_NAME, refresh_batch_status
from app.models import (
    Company,
    CompanyFieldExtraction,
    DiscoveryBatch,
    DiscoveryBatchItem,
    PageRetrieval,
    WorkflowExecution,
)
from app.models.enums import (
    BatchItemOutcome,
    BatchStatus,
    ExecutionStatus,
    FieldStatus,
    ResearchStatus,
    SourceType,
    WorkflowStatus,
)
from app.repositories import companies as repo
from app.schemas.discovery import (
    BatchCounts,
    BatchListItem,
    BatchResultItem,
    BatchResultsOut,
    BatchStatusOut,
    CompanyProgress,
    CompanyResearchOut,
    DiscoveryEntryResult,
    DiscoverySubmissionResult,
    DiscoverySummary,
    FieldExtractionOut,
    PageRetrievalOut,
)
from app.utils.url import InvalidWebsiteError, name_from_domain, normalise_website

logger = logging.getLogger("app.discovery")

_METHOD = {
    SourceType.MANUAL_SUBMISSION: "dashboard_paste",
    SourceType.CSV_UPLOAD: "dashboard_csv",
    SourceType.API: "api",
    SourceType.RSS_FEED: "rss",
}
_RESEARCHABLE_AGAIN = {ResearchStatus.NOT_STARTED.value, ResearchStatus.INCOMPLETE.value}


class BatchTooLargeError(AppError):
    status_code = 413
    code = "batch_too_large"


class NothingToRetryError(AppError):
    status_code = 409
    code = "nothing_to_retry"


@dataclass
class Entry:
    raw: str
    row_number: int | None = None


# --------------------------------------------------------------------------- submit


def submit(
    db: Session, entries: list[Entry], source_type: SourceType, *, file_name: str | None = None
) -> tuple[DiscoverySubmissionResult, list[uuid.UUID]]:
    """Returns the submission result and the execution ids to hand to the runner."""
    limit = get_settings().max_discovery_batch
    if len(entries) > limit:
        raise BatchTooLargeError(f"At most {limit} websites can be submitted at once.")

    batch = DiscoveryBatch(source_type=source_type.value, status=BatchStatus.VALIDATING.value, file_name=file_name)
    db.add(batch)
    db.flush()

    items: list[DiscoveryBatchItem] = []
    seen: set[str] = set()
    candidates: list[tuple[DiscoveryBatchItem, str, str]] = []  # item, domain, normalised url
    for position, entry in enumerate(entries):
        raw = (entry.raw or "").strip()
        item = DiscoveryBatchItem(batch_id=batch.id, position=position, row_number=entry.row_number,
                                  raw_input=raw[:2048], outcome=BatchItemOutcome.INVALID.value, message="")
        items.append(item)
        if not raw:
            item.outcome, item.message = BatchItemOutcome.BLANK.value, "Blank row"
            continue
        try:
            site = normalise_website(raw)
        except InvalidWebsiteError as exc:
            item.message = str(exc)[:300]
            continue
        item.domain = site.domain
        if site.domain in seen:
            item.outcome, item.message = BatchItemOutcome.DUPLICATE_IN_BATCH.value, "Appears earlier in this submission"
            continue
        seen.add(site.domain)
        candidates.append((item, site.domain, site.url))

    existing = repo.find_by_domains(db, (domain for _, domain, _ in candidates))
    active = _companies_with_active_research(db, [c.id for c in existing.values()])
    new_executions: list[WorkflowExecution] = []

    for item, domain, url in candidates:
        company = existing.get(domain)
        if company is None:
            new_id = repo.insert_company_if_absent(
                db, {"name": name_from_domain(domain), "website_url": url, "domain": domain,
                     "workflow_status": WorkflowStatus.QUEUED.value,
                     "research_status": ResearchStatus.NOT_STARTED.value},
            )
            if new_id is None:  # inserted concurrently by another request
                company = repo.find_by_domains(db, [domain])[domain]
            else:
                company = db.get(Company, new_id)
                item.outcome, item.message = BatchItemOutcome.CREATED.value, "New company — research queued"
        else:
            if company.id in active:
                item.outcome, item.message = BatchItemOutcome.ALREADY_EXISTS.value, "Research already in progress"
            elif company.research_status in _RESEARCHABLE_AGAIN:
                item.outcome, item.message = BatchItemOutcome.REQUEUED.value, "Already in workspace — research queued"
            else:
                item.outcome, item.message = BatchItemOutcome.ALREADY_EXISTS.value, "Already in workspace and researched"
        item.company_id = company.id

        if item.outcome in (BatchItemOutcome.CREATED.value, BatchItemOutcome.REQUEUED.value):
            repo.add_discovery_source(
                db, company_id=company.id, source_type=source_type.value, source_url=None,
                submitted_url=item.raw_input, batch_id=batch.id, discovery_method=_METHOD[source_type],
            )
            execution = _new_execution(db, company, batch.id)
            item.execution_id = execution.id
            active.add(company.id)
            new_executions.append(execution)

    db.add_all(items)
    db.flush()
    batch.status = BatchStatus.QUEUED.value
    if not new_executions:
        refresh_batch_status(db, batch.id)
    db.commit()

    summary = _summary(items)
    logger.info("Discovery batch %s: %s", batch.id, summary.model_dump())
    result = DiscoverySubmissionResult(
        batch_id=batch.id,
        status=BatchStatus(batch.status),
        summary=summary,
        results=[_entry(i) for i in items],
    )
    return result, [e.id for e in new_executions]


def _new_execution(db: Session, company: Company, batch_id: uuid.UUID) -> WorkflowExecution:
    execution = WorkflowExecution(company_id=company.id, workflow_name=WORKFLOW_NAME, batch_id=batch_id,
                                  status=ExecutionStatus.QUEUED.value)
    db.add(execution)
    company.workflow_status = WorkflowStatus.QUEUED.value
    db.flush()
    return execution


def _companies_with_active_research(db: Session, company_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not company_ids:
        return set()
    active = [s.value for s in ExecutionStatus if not s.is_terminal]
    return set(db.scalars(
        select(WorkflowExecution.company_id).where(
            WorkflowExecution.company_id.in_(company_ids), WorkflowExecution.status.in_(active)
        )
    ))


# --------------------------------------------------------------------------- retry


def retry_batch(db: Session, batch_id: uuid.UUID) -> list[uuid.UUID]:
    """Queue a fresh run for companies in the batch whose last run failed or was partial.

    The same company record is reused — retrying never creates duplicates.
    """
    batch = db.scalar(select(DiscoveryBatch).where(DiscoveryBatch.id == batch_id).with_for_update())
    if batch is None:
        raise NotFoundError("Discovery batch not found.")
    retryable = {ExecutionStatus.FAILED.value, ExecutionStatus.PARTIALLY_COMPLETED.value}
    new_ids = []
    for item in batch.items:
        if item.execution_id is None:
            continue
        previous = db.get(WorkflowExecution, item.execution_id)
        if previous is None or previous.status not in retryable:
            continue
        company = db.get(Company, item.company_id)
        execution = _new_execution(db, company, batch.id)
        item.execution_id = execution.id
        new_ids.append(execution.id)
    if not new_ids:
        raise NothingToRetryError("No failed or partially completed companies to retry in this batch.")
    batch.completed_at = None
    db.flush()
    refresh_batch_status(db, batch.id)
    db.commit()
    return new_ids


# --------------------------------------------------------------------------- read models


def list_batches(db: Session, limit: int) -> list[BatchListItem]:
    rows = db.execute(
        select(DiscoveryBatch, func.count(DiscoveryBatchItem.id))
        .join(DiscoveryBatchItem, DiscoveryBatchItem.batch_id == DiscoveryBatch.id, isouter=True)
        .group_by(DiscoveryBatch.id)
        .order_by(DiscoveryBatch.submitted_at.desc())
        .limit(limit)
    ).all()
    return [
        BatchListItem(id=b.id, status=b.status, source_type=b.source_type, file_name=b.file_name,
                      submitted_at=b.submitted_at, completed_at=b.completed_at, received=n)
        for b, n in rows
    ]


def batch_status(db: Session, batch_id: uuid.UUID) -> BatchStatusOut:
    batch = _get_batch(db, batch_id)
    progress = _progress_for(db, [i.execution_id for i in batch.items if i.execution_id])
    counts = BatchCounts(
        total=len(progress),
        queued=sum(p.status == ExecutionStatus.QUEUED for p in progress),
        in_progress=sum(not p.status.is_terminal and p.status != ExecutionStatus.QUEUED for p in progress),
        completed=sum(p.status == ExecutionStatus.COMPLETED for p in progress),
        partially_completed=sum(p.status == ExecutionStatus.PARTIALLY_COMPLETED for p in progress),
        failed=sum(p.status in (ExecutionStatus.FAILED, ExecutionStatus.CANCELLED) for p in progress),
    )
    return BatchStatusOut(
        id=batch.id, status=batch.status, source_type=batch.source_type, file_name=batch.file_name,
        submitted_at=batch.submitted_at, completed_at=batch.completed_at, summary=_summary(batch.items),
        counts=counts, companies=progress,
    )


def batch_results(db: Session, batch_id: uuid.UUID) -> BatchResultsOut:
    batch = _get_batch(db, batch_id)
    progress = {p.execution_id: p for p in _progress_for(db, [i.execution_id for i in batch.items if i.execution_id])}
    missing = _unavailable_by_execution(db, list(progress))
    companies = {c.id: c for c in db.scalars(
        select(Company).where(Company.id.in_([i.company_id for i in batch.items if i.company_id]))
    )}
    items = []
    for i in batch.items:
        p = progress.get(i.execution_id) if i.execution_id else None
        company = companies.get(i.company_id) if i.company_id else None
        items.append(BatchResultItem(
            **_entry(i).model_dump(),
            company_name=company.name if company else None,
            execution_status=p.status if p else None,
            research_status=company.research_status if company else None,
            unavailable_fields=missing.get(i.execution_id, []) if i.execution_id else [],
            error_details=p.error_details if p else None,
        ))
    return BatchResultsOut(batch_id=batch.id, status=batch.status, summary=_summary(batch.items), items=items)


def company_research(db: Session, company: Company) -> CompanyResearchOut:
    latest = db.scalar(
        select(WorkflowExecution)
        .where(WorkflowExecution.company_id == company.id, WorkflowExecution.workflow_name == WORKFLOW_NAME)
        .order_by(WorkflowExecution.created_at.desc())
        .limit(1)
    )
    if latest is None:
        return CompanyResearchOut(company_id=company.id, research_status=company.research_status, execution=None,
                                  pages=[], fields=[], unavailable_fields=[])
    # Show the latest run that produced output; an in-flight run has none yet.
    shown = latest
    if not ExecutionStatus(latest.status).is_terminal:
        done = db.scalar(
            select(WorkflowExecution)
            .where(WorkflowExecution.company_id == company.id, WorkflowExecution.workflow_name == WORKFLOW_NAME,
                   WorkflowExecution.status.in_([s.value for s in ExecutionStatus if s.is_terminal]))
            .order_by(WorkflowExecution.created_at.desc()).limit(1)
        )
        shown = done or latest
    pages = db.scalars(
        select(PageRetrieval).where(PageRetrieval.execution_id == shown.id).order_by(PageRetrieval.retrieved_at,
                                                                                    PageRetrieval.id)
    ).all()
    fields = db.scalars(
        select(CompanyFieldExtraction).where(CompanyFieldExtraction.execution_id == shown.id)
    ).all()
    order = {f: n for n, f in enumerate(("name", "website", "description", "product_or_service", "industry",
                                         "business_model", "target_customers", "geographic_market",
                                         "company_size", "funding_stage"))}
    fields = sorted(fields, key=lambda f: order.get(f.field, 99))
    return CompanyResearchOut(
        company_id=company.id,
        research_status=company.research_status,
        execution=_progress_for(db, [latest.id])[0],
        pages=[
            PageRetrievalOut(
                id=p.id, url=p.url, final_url=p.final_url, page_type=p.page_type, status=p.status,
                http_status=p.http_status, failure_reason=p.failure_reason, title=p.title,
                retrieved_at=p.retrieved_at, duration_ms=p.duration_ms, text_length=len(p.readable_text or ""),
            )
            for p in pages
        ],
        fields=[FieldExtractionOut.model_validate(f) for f in fields],
        unavailable_fields=[f.field for f in fields if f.status == FieldStatus.NOT_AVAILABLE.value],
    )


def _get_batch(db: Session, batch_id: uuid.UUID) -> DiscoveryBatch:
    batch = db.get(DiscoveryBatch, batch_id)
    if batch is None:
        raise NotFoundError("Discovery batch not found.")
    return batch


def _progress_for(db: Session, execution_ids: list[uuid.UUID]) -> list[CompanyProgress]:
    if not execution_ids:
        return []
    rows = db.execute(
        select(WorkflowExecution, Company)
        .join(Company, Company.id == WorkflowExecution.company_id)
        .where(WorkflowExecution.id.in_(execution_ids))
    ).all()
    by_id = {
        ex.id: CompanyProgress(
            execution_id=ex.id, company_id=c.id, domain=c.domain, name=c.name, status=ex.status,
            research_status=c.research_status, started_at=ex.started_at, completed_at=ex.completed_at,
            pages_selected=ex.pages_selected, pages_retrieved=ex.pages_retrieved, error_details=ex.error_details,
        )
        for ex, c in rows
    }
    return [by_id[i] for i in execution_ids if i in by_id]


def _unavailable_by_execution(db: Session, execution_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    if not execution_ids:
        return {}
    out: dict[uuid.UUID, list[str]] = {}
    for ex_id, field in db.execute(
        select(CompanyFieldExtraction.execution_id, CompanyFieldExtraction.field).where(
            CompanyFieldExtraction.execution_id.in_(execution_ids),
            CompanyFieldExtraction.status == FieldStatus.NOT_AVAILABLE.value,
        )
    ):
        out.setdefault(ex_id, []).append(field)
    return out


def _entry(item: DiscoveryBatchItem) -> DiscoveryEntryResult:
    return DiscoveryEntryResult(
        position=item.position, row_number=item.row_number, input=item.raw_input, outcome=item.outcome,
        domain=item.domain, company_id=item.company_id, execution_id=item.execution_id, message=item.message,
    )


def _summary(items: list[DiscoveryBatchItem]) -> DiscoverySummary:
    def n(outcome: BatchItemOutcome) -> int:
        return sum(i.outcome == outcome.value for i in items)

    return DiscoverySummary(
        received=len(items),
        created=n(BatchItemOutcome.CREATED),
        requeued=n(BatchItemOutcome.REQUEUED),
        already_exists=n(BatchItemOutcome.ALREADY_EXISTS),
        duplicate_in_batch=n(BatchItemOutcome.DUPLICATE_IN_BATCH),
        invalid=n(BatchItemOutcome.INVALID),
        blank=n(BatchItemOutcome.BLANK),
    )
