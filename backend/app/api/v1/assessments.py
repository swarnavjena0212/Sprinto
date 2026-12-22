"""Per-company research read endpoints plus the human decision audit trail.

Evidence, assessments and signals are produced by agents in later phases.
Until then these return empty results — never fabricated ones.
"""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.repositories import research as repo
from app.schemas.common import ErrorResponse
from app.schemas.research import DecisionCreate, DecisionOut, EvidenceOut
from app.services import decisions as decision_service
from app.schemas.discovery import CompanyResearchOut
from app.services import discovery as discovery_service
from app.services.companies import ensure_company_exists, get_company_or_404

router = APIRouter(prefix="/companies/{company_id}", tags=["research"])
_404 = {404: {"model": ErrorResponse, "description": "Company not found"}}


@router.get(
    "/research",
    response_model=CompanyResearchOut,
    summary="Website research for a company",
    description=(
        "Latest discovery run: pages attempted (with retrieval status), every extracted field with its source "
        "URL, excerpt, method and confidence, and which fields were not available."
    ),
    responses=_404,
)
def research(company_id: uuid.UUID, db: Session = Depends(get_db)) -> CompanyResearchOut:
    return discovery_service.company_research(db, get_company_or_404(db, company_id))


@router.get("/evidence", response_model=list[EvidenceOut], summary="Evidence records", responses=_404)
def evidence(company_id: uuid.UUID, db: Session = Depends(get_db)) -> list[EvidenceOut]:
    ensure_company_exists(db, company_id)
    return [EvidenceOut.model_validate(e) for e in repo.list_evidence(db, company_id)]


@router.get("/decisions", response_model=list[DecisionOut], summary="Decision audit trail", responses=_404)
def decisions(company_id: uuid.UUID, db: Session = Depends(get_db)) -> list[DecisionOut]:
    ensure_company_exists(db, company_id)
    return [DecisionOut.model_validate(d) for d in repo.list_decisions(db, company_id)]


@router.post(
    "/decisions",
    response_model=DecisionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Record a human decision",
    description="Appends to the audit trail. Earlier decisions are never modified.",
    responses={**_404, 422: {"model": ErrorResponse, "description": "Invalid decision"}},
)
def record_decision(company_id: uuid.UUID, payload: DecisionCreate, db: Session = Depends(get_db)) -> DecisionOut:
    return DecisionOut.model_validate(decision_service.record_decision(db, company_id, payload))
