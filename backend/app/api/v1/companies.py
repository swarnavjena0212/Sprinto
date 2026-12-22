import math
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.models.enums import WorkflowStatus
from app.repositories import companies as repo
from app.schemas.common import ErrorResponse, Page
from app.schemas.company import CompanyCreate, CompanyDetailOut, CompanyOut, CompanySort
from app.services import companies as service

router = APIRouter(prefix="/companies", tags=["companies"])

_ERRORS = {
    404: {"model": ErrorResponse, "description": "Company not found"},
    422: {"model": ErrorResponse, "description": "Invalid input"},
    503: {"model": ErrorResponse, "description": "Database unavailable"},
}


@router.get("", response_model=Page[CompanyOut], summary="List companies", responses={503: _ERRORS[503]})
def list_companies(
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(20, ge=1, le=get_settings().max_page_size),
    search: str | None = Query(None, max_length=200, description="Matches name or domain (case-insensitive)."),
    status_filter: list[WorkflowStatus] | None = Query(None, alias="status", description="Repeat to filter by several."),
    sort: CompanySort = Query(CompanySort.DISCOVERED_DESC),
) -> Page[CompanyOut]:
    items, total = repo.list_companies(
        db,
        search=search or None,
        statuses=[s.value for s in status_filter] if status_filter else None,
        sort=sort,
        page=page,
        page_size=page_size,
    )
    return Page[CompanyOut](
        items=[CompanyOut.model_validate(c) for c in items],
        total=total,
        page=page,
        page_size=page_size,
        pages=math.ceil(total / page_size) if total else 0,
    )


@router.post(
    "",
    response_model=CompanyDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a company record",
    responses={409: {"model": ErrorResponse, "description": "Domain already exists"}, 422: _ERRORS[422]},
)
def create_company(payload: CompanyCreate, db: Session = Depends(get_db)) -> CompanyDetailOut:
    return CompanyDetailOut.model_validate(service.create_company(db, payload))


@router.get(
    "/{company_id}",
    response_model=CompanyDetailOut,
    summary="Get one company",
    responses={404: _ERRORS[404], 422: _ERRORS[422]},
)
def get_company(company_id: uuid.UUID, db: Session = Depends(get_db)) -> CompanyDetailOut:
    return CompanyDetailOut.model_validate(service.get_company_or_404(db, company_id, with_sources=True))
