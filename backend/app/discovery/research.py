"""Research one company: retrieve → extract → validate → persist.

Each stage is committed as it starts so the dashboard can show real progress.
Any exception is caught and recorded on this company's execution only; other
companies in the batch carry on.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import timedelta, UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.discovery.extract import FIELD_CATEGORY, FieldResult, SourcePage, extract_all
from app.discovery.fetcher import FetchResult, WebsiteFetcher
from app.discovery.html import ParsedPage, parse_html
from app.discovery.pages import select_pages
from app.discovery.validate import validate_fields
from app.models import (
    Company,
    CompanyFieldExtraction,
    DiscoveryBatch,
    DiscoveryBatchItem,
    Evidence,
    PageRetrieval,
    WorkflowExecution,
)
from app.models.enums import (
    BatchItemOutcome,
    BatchStatus,
    ExecutionStatus,
    FieldStatus,
    PageType,
    ResearchStatus,
    RetrievalStatus,
    WorkflowStatus,
)
from app.utils.url import name_from_domain

logger = logging.getLogger("app.discovery.research")

FetcherFactory = Callable[[str], WebsiteFetcher]
WORKFLOW_NAME = "company_discovery"

# Company columns filled from extracted fields (website is already known).
_COMPANY_COLUMNS = {
    "name": "name",
    "description": "description",
    "product_or_service": "product_or_service",
    "industry": "industry",
    "business_model": "business_model",
    "target_customers": "target_customers",
    "geographic_market": "geographic_market",
    "company_size": "company_size",
    "funding_stage": "funding_stage",
}
# Without these the record is not usable, so research is marked incomplete.
_ESSENTIAL_FIELDS = ("name", "description")
_COLUMN_LIMITS = {"name": 200, "industry": 120, "business_model": 300, "product_or_service": 300,
                  "target_customers": 300, "geographic_market": 200, "company_size": 120}


def default_fetcher_factory(domain: str) -> WebsiteFetcher:
    return WebsiteFetcher(domain)


def now() -> datetime:
    return datetime.now(UTC)


def _set_stage(session_factory: sessionmaker, execution_id: uuid.UUID, status: ExecutionStatus) -> None:
    with session_factory() as db:
        ex = db.get(WorkflowExecution, execution_id)
        if ex is not None:
            ex.status = status.value
            db.commit()


def run_execution(
    execution_id: uuid.UUID, *, session_factory: sessionmaker, fetcher_factory: FetcherFactory
) -> None:
    settings = get_settings()
    with session_factory() as db:
        # Claimed under a lock: startup recovery and a resumed automatic run may both hold this id.
        ex = db.scalar(select(WorkflowExecution).where(WorkflowExecution.id == execution_id).with_for_update())
        if ex is None or ex.status != ExecutionStatus.QUEUED.value:
            return
        company = db.get(Company, ex.company_id)
        domain, website_url, company_id, batch_id = company.domain, company.website_url, company.id, ex.batch_id
        ex.status = ExecutionStatus.FETCHING_WEBSITE.value
        ex.started_at = now()
        company.research_status = ResearchStatus.IN_PROGRESS.value
        company.workflow_status = WorkflowStatus.RESEARCHING.value
        db.commit()

    fetcher: WebsiteFetcher | None = None
    try:
        fetcher = fetcher_factory(domain)
        # 1. Homepage (https first; plain http only if https cannot connect at all).
        home = fetcher.fetch_page(website_url)
        if home.status == RetrievalStatus.FAILED and home.http_status is None and website_url.startswith("https://"):
            http_home = fetcher.fetch_page("http://" + website_url[len("https://"):])
            if http_home.ok:
                home = http_home
        fetched: list[tuple[PageType, FetchResult, ParsedPage | None]] = []
        home_parsed = parse_html(home.html, home.final_url or home.url) if home.ok else None
        if home_parsed and home_parsed.has_password_field and len(home_parsed.text) < 400:
            home.status, home.failure_reason = RetrievalStatus.LOGIN_REQUIRED, "Homepage is a login page."
            home_parsed = None
        fetched.append((PageType.HOMEPAGE, home, home_parsed))

        # 2. A few relevant internal pages, only from links found on the homepage.
        selected = []
        if home_parsed:
            selected = select_pages(
                home_parsed.links,
                domain=domain,
                homepage_url=home.final_url or home.url,
                wanted=settings.discovery_page_types,
                limit=settings.max_extra_pages_per_company,
            )
            for page in selected:
                result = fetcher.fetch_page(page.url)
                parsed = parse_html(result.html, result.final_url or result.url) if result.ok else None
                fetched.append((page.page_type, result, parsed))

        # 3. Extract + validate.
        _set_stage(session_factory, execution_id, ExecutionStatus.EXTRACTING_INFORMATION)
        fields: list[FieldResult] = []
        if home_parsed:
            sources = [SourcePage(pt, r.final_url or r.url, p) for pt, r, p in fetched if p is not None]
            fields = validate_fields(extract_all(sources, domain=domain, website_url=home.final_url or home.url))

        # 4. Persist everything in one transaction.
        _set_stage(session_factory, execution_id, ExecutionStatus.SAVING_RECORDS)
        with session_factory() as db:
            _persist(db, execution_id, company_id, fetched, fields, selected_count=len(selected))
            db.commit()
    except Exception:  # noqa: BLE001 — one company must never take down the batch
        logger.exception("Discovery failed for %s", domain)
        with session_factory() as db:
            ex = db.get(WorkflowExecution, execution_id)
            company = db.get(Company, company_id)
            ex.status = ExecutionStatus.FAILED.value
            ex.completed_at = now()
            ex.error_details = "Unexpected error while researching this company. Retry may help."
            company.research_status = ResearchStatus.INCOMPLETE.value
            company.workflow_status = WorkflowStatus.NEW.value
            db.commit()
    finally:
        if fetcher is not None:
            fetcher.close()
        if batch_id is not None:
            with session_factory() as db:
                refresh_batch_status(db, batch_id)
                db.commit()


def _persist(
    db: Session,
    execution_id: uuid.UUID,
    company_id: uuid.UUID,
    fetched: list[tuple[PageType, FetchResult, ParsedPage | None]],
    fields: list[FieldResult],
    *,
    selected_count: int,
) -> None:
    ex = db.get(WorkflowExecution, execution_id)
    company = db.get(Company, company_id)
    collected_at = now()

    retrieval_by_url: dict[str, PageRetrieval] = {}
    last_at = None
    for page_type, result, parsed in fetched:
        # Keep stored times strictly in fetch order (fast fetches can share a clock tick).
        at = result.fetched_at
        if last_at is not None and at <= last_at:
            at = last_at + timedelta(microseconds=1)
        last_at = at
        row = PageRetrieval(
            execution_id=execution_id,
            company_id=company_id,
            url=result.url,
            final_url=result.final_url,
            page_type=page_type.value,
            status=result.status.value,
            http_status=result.http_status,
            failure_reason=result.failure_reason,
            title=(parsed.title[:500] if parsed and parsed.title else None),
            meta_description=parsed.meta_description if parsed else None,
            readable_text=parsed.text if parsed else None,
            content_sha256=result.content_sha256,
            retrieved_at=at,
            duration_ms=result.duration_ms,
        )
        db.add(row)
        retrieval_by_url[result.final_url or result.url] = row
        retrieval_by_url.setdefault(result.url, row)
    db.flush()

    previous = _previous_values(db, company_id, execution_id)
    for f in fields:
        evidence = None
        if f.status != FieldStatus.NOT_AVAILABLE:
            retrieval = retrieval_by_url.get(f.source_url or "")
            evidence = Evidence(
                company_id=company_id,
                source_url=f.source_url or company.website_url,
                page_title=retrieval.title if retrieval else None,
                excerpt=f.excerpt or f.value or "",
                category=FIELD_CATEGORY[f.field].value,
                kind=f.evidence_kind.value,
                collected_at=collected_at,
                source_available=True,
                reliability_notes=f"{f.field}: {f.method.value}, confidence {f.confidence.value if f.confidence else 'n/a'}"
                + ("" if f.status == FieldStatus.OBSERVED else " — rule-based interpretation, not a stated fact"),
                execution_id=execution_id,
                retrieval_id=retrieval.id if retrieval else None,
            )
            db.add(evidence)
            db.flush()
            _apply_to_company(company, f, previous.get(f.field))
        db.add(
            CompanyFieldExtraction(
                company_id=company_id,
                execution_id=execution_id,
                field=f.field,
                value=f.value,
                status=f.status.value,
                method=f.method.value,
                confidence=f.confidence.value if f.confidence else None,
                source_url=f.source_url,
                excerpt=f.excerpt,
                evidence_id=evidence.id if evidence else None,
                extracted_at=collected_at,
            )
        )

    home = fetched[0][1]
    extra = fetched[1:]
    retrieved_extra = sum(1 for _, r, _p in extra if r.ok)
    ex.pages_selected = selected_count
    ex.pages_retrieved = (1 if home.ok and fetched[0][2] else 0) + retrieved_extra
    ex.completed_at = now()
    company.last_researched_at = ex.completed_at

    if fetched[0][2] is None:
        ex.status = ExecutionStatus.FAILED.value
        ex.error_details = f"Homepage not retrieved: {home.failure_reason or home.status.value}"
        company.research_status = ResearchStatus.INCOMPLETE.value
        company.workflow_status = WorkflowStatus.NEW.value
        return

    missing_essential = [f.field for f in fields if f.field in _ESSENTIAL_FIELDS and f.status == FieldStatus.NOT_AVAILABLE]
    failed_pages = [r for _, r, _p in extra if not r.ok]
    problems = []
    if failed_pages:
        problems.append(f"{len(failed_pages)} of {len(extra)} additional pages could not be retrieved")
    if missing_essential:
        problems.append("missing " + ", ".join(missing_essential))
    company.workflow_status = WorkflowStatus.RESEARCHED.value
    if problems:
        ex.status = ExecutionStatus.PARTIALLY_COMPLETED.value
        ex.error_details = "; ".join(problems).capitalize() + "."
        company.research_status = ResearchStatus.INCOMPLETE.value
    else:
        ex.status = ExecutionStatus.COMPLETED.value
        company.research_status = ResearchStatus.COMPLETE.value


def _previous_values(db: Session, company_id: uuid.UUID, execution_id: uuid.UUID) -> dict[str, str | None]:
    """Values written by the most recent earlier discovery run, per field."""
    rows = db.execute(
        select(CompanyFieldExtraction.field, CompanyFieldExtraction.value)
        .where(CompanyFieldExtraction.company_id == company_id, CompanyFieldExtraction.execution_id != execution_id)
        .order_by(CompanyFieldExtraction.extracted_at.desc())
    ).all()
    out: dict[str, str | None] = {}
    for field, value in rows:
        out.setdefault(field, value)
    return out


def _apply_to_company(company: Company, f: FieldResult, previous: str | None) -> None:
    """Fill a company column from research without overwriting values a person entered."""
    column = _COMPANY_COLUMNS.get(f.field)
    if column is None:
        return
    current = getattr(company, column)
    placeholder = column == "name" and current == name_from_domain(company.domain)
    if current is None or current == previous or placeholder:
        value = f.value
        if value and column in _COLUMN_LIMITS:
            value = value[: _COLUMN_LIMITS[column]]
        setattr(company, column, value)


def refresh_batch_status(db: Session, batch_id: uuid.UUID) -> None:
    """Recompute a batch's status from its items and their current executions."""
    batch = db.scalar(select(DiscoveryBatch).where(DiscoveryBatch.id == batch_id).with_for_update())
    if batch is None:
        return
    exec_ids = [
        e for e in db.scalars(
            select(DiscoveryBatchItem.execution_id).where(
                DiscoveryBatchItem.batch_id == batch_id, DiscoveryBatchItem.execution_id.is_not(None)
            )
        )
    ]
    if not exec_ids:
        outcomes = set(db.scalars(select(DiscoveryBatchItem.outcome).where(DiscoveryBatchItem.batch_id == batch_id)))
        usable = outcomes & {BatchItemOutcome.ALREADY_EXISTS.value}
        batch.status = (BatchStatus.COMPLETED if usable else BatchStatus.FAILED).value
        batch.completed_at = batch.completed_at or now()
        return
    counts = dict(
        db.execute(
            select(WorkflowExecution.status, func.count())
            .where(WorkflowExecution.id.in_(exec_ids))
            .group_by(WorkflowExecution.status)
        ).all()
    )
    total = sum(counts.values())
    terminal = {s.value for s in ExecutionStatus if s.is_terminal}
    done = sum(n for s, n in counts.items() if s in terminal)
    if done < total:
        batch.status = (BatchStatus.QUEUED if counts.get(ExecutionStatus.QUEUED.value) == total
                        else BatchStatus.PROCESSING).value
        batch.completed_at = None
        return
    if counts.get(ExecutionStatus.COMPLETED.value, 0) == total:
        batch.status = BatchStatus.COMPLETED.value
    elif counts.get(ExecutionStatus.FAILED.value, 0) + counts.get(ExecutionStatus.CANCELLED.value, 0) == total:
        batch.status = BatchStatus.FAILED.value
    else:
        batch.status = BatchStatus.PARTIALLY_COMPLETED.value
    batch.completed_at = now()
