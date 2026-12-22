import uuid

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.discovery.csv_input import parse_csv
from app.discovery.runner import get_runner
from app.models.enums import SourceType
from app.schemas.common import ErrorResponse
from app.schemas.discovery import (
    BatchListItem,
    BatchResultsOut,
    BatchStatusOut,
    DiscoverySubmission,
    DiscoverySubmissionResult,
)
from app.services import discovery as service

router = APIRouter(prefix="/discovery", tags=["discovery"])

_E = {
    404: {"model": ErrorResponse, "description": "Batch not found"},
    413: {"model": ErrorResponse, "description": "Too many websites in one submission"},
    422: {"model": ErrorResponse, "description": "Invalid request or CSV"},
    503: {"model": ErrorResponse, "description": "Database unavailable"},
}


@router.post(
    "/submit",
    response_model=DiscoverySubmissionResult,
    summary="Submit company websites",
    description=(
        "Validates, normalises and de-duplicates each website, records new companies and queues website "
        "research for them (and for existing companies whose research is incomplete). Returns immediately; "
        "poll `GET /discovery/{batch_id}` for progress."
    ),
    responses={413: _E[413], 422: _E[422], 503: _E[503]},
)
def submit(payload: DiscoverySubmission, db: Session = Depends(get_db), runner=Depends(get_runner)):
    entries = [service.Entry(raw=w) for w in payload.websites]
    result, execution_ids = service.submit(db, entries, payload.source_type)
    runner.enqueue(execution_ids)
    return result


@router.post(
    "/upload",
    response_model=DiscoverySubmissionResult,
    summary="Upload a CSV of company websites",
    description=(
        "Multipart form with a `file` field. The CSV needs a header row with one of: website, url, domain, "
        "company_website, website_url, homepage. Blank, invalid and duplicate rows are reported with their "
        "line numbers."
    ),
    responses={413: _E[413], 422: _E[422], 503: _E[503]},
)
async def upload(file: UploadFile = File(...), db: Session = Depends(get_db), runner=Depends(get_runner)):
    settings = get_settings()
    data = await file.read(settings.max_csv_bytes + 1)
    rows = parse_csv(file.filename, file.content_type, data, max_bytes=settings.max_csv_bytes,
                     max_rows=settings.max_discovery_batch)
    entries = [service.Entry(raw=r.value, row_number=r.row_number) for r in rows]
    result, execution_ids = service.submit(db, entries, SourceType.CSV_UPLOAD, file_name=(file.filename or "")[:255])
    runner.enqueue(execution_ids)
    return result


@router.get("", response_model=list[BatchListItem], summary="Recent discovery batches")
def list_batches(limit: int = Query(10, ge=1, le=50), db: Session = Depends(get_db)):
    return service.list_batches(db, limit)


@router.get(
    "/{batch_id}",
    response_model=BatchStatusOut,
    summary="Batch progress",
    description="Overall status plus the current stage of every company being researched. Designed for polling.",
    responses={404: _E[404]},
)
def batch_status(batch_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.batch_status(db, batch_id)


@router.get(
    "/{batch_id}/results",
    response_model=BatchResultsOut,
    summary="Batch results",
    description="Every submitted entry with its validation outcome and, where researched, which fields were unavailable.",
    responses={404: _E[404]},
)
def batch_results(batch_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.batch_results(db, batch_id)


@router.post(
    "/{batch_id}/retry",
    response_model=BatchStatusOut,
    summary="Retry failed or partial companies",
    description="Queues a new research run for companies whose last run failed or was partial. Reuses the same company records.",
    responses={404: _E[404], 409: {"model": ErrorResponse, "description": "Nothing to retry"}},
)
def retry(batch_id: uuid.UUID, db: Session = Depends(get_db), runner=Depends(get_runner)):
    execution_ids = service.retry_batch(db, batch_id)
    runner.enqueue(execution_ids)
    return service.batch_status(db, batch_id)
