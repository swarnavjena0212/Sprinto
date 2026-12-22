"""ICP qualification endpoints (Part 5)."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.discovery.runner import get_runner
from app.qualification.llm import get_llm_provider_factory
from app.schemas.common import ErrorResponse
from app.schemas.qualification import (
    AgentRunOut,
    AssessmentDetailOut,
    AssessmentSummaryOut,
    QualificationQueueItem,
)
from app.services import qualification as service
from app.services.companies import ensure_company_exists

router = APIRouter(prefix="/companies/{company_id}", tags=["icp-qualification"])
queue_router = APIRouter(tags=["icp-qualification"])
_START_ERRORS = {
    404: {"model": ErrorResponse, "description": "Company not found"},
    409: {"model": ErrorResponse, "description": "Already assessed (use reassess), run in progress, or no "
                                                 "completed website research yet"},
    503: {"model": ErrorResponse, "description": "Gemini is not configured (GEMINI_API_KEY missing)"},
}


@router.post("/qualify", response_model=AgentRunOut, status_code=status.HTTP_202_ACCEPTED,
             summary="Start ICP qualification", responses=_START_ERRORS,
             description="Starts the ICP qualification agent in the background. Poll `GET /qualification` for "
                         "progress. Refused if the company already has an assessment — use `/reassess`.")
def qualify(company_id: uuid.UUID, db: Session = Depends(get_db), runner=Depends(get_runner),
            provider_factory=Depends(get_llm_provider_factory)) -> AgentRunOut:
    return service.start(db, company_id, runner=runner, provider_factory=provider_factory, reassess=False)


@router.post("/reassess", response_model=AgentRunOut, status_code=status.HTTP_202_ACCEPTED,
             summary="Run a new ICP assessment", responses=_START_ERRORS,
             description="Creates a new assessment. Earlier assessments and reviewer decisions are kept as history.")
def reassess(company_id: uuid.UUID, db: Session = Depends(get_db), runner=Depends(get_runner),
             provider_factory=Depends(get_llm_provider_factory)) -> AgentRunOut:
    return service.start(db, company_id, runner=runner, provider_factory=provider_factory, reassess=True)


@router.get("/qualification", response_model=AgentRunOut | None, summary="Latest qualification run status",
            description="`null` if qualification was never started. `result_id` is the saved assessment.")
def qualification_run(company_id: uuid.UUID, db: Session = Depends(get_db)) -> AgentRunOut | None:
    ensure_company_exists(db, company_id)
    return service.latest_run(db, company_id)


@router.get("/assessment", response_model=AssessmentDetailOut | None, summary="Latest ICP assessment",
            description="Full detail: dimensions, evidence, score breakdown, model/prompt/scoring versions and "
                        "reviewer decisions. `null` when never assessed.")
def latest_assessment(company_id: uuid.UUID, db: Session = Depends(get_db)) -> AssessmentDetailOut | None:
    ensure_company_exists(db, company_id)
    return service.detail(db, company_id)


@router.get("/assessments", response_model=list[AssessmentSummaryOut], summary="Assessment history",
            description="Every assessment for the company, newest first. Nothing is overwritten.")
def assessments(company_id: uuid.UUID, db: Session = Depends(get_db)) -> list[AssessmentSummaryOut]:
    ensure_company_exists(db, company_id)
    return service.history(db, company_id)


@router.get("/assessments/{assessment_id}", response_model=AssessmentDetailOut, summary="One assessment",
            responses={404: {"model": ErrorResponse, "description": "Not found"}})
def assessment(company_id: uuid.UUID, assessment_id: uuid.UUID, db: Session = Depends(get_db)) -> AssessmentDetailOut:
    from app.core.errors import NotFoundError

    ensure_company_exists(db, company_id)
    out = service.detail(db, company_id, assessment_id)
    if out is None:
        raise NotFoundError("Assessment not found.")
    return out


@queue_router.get("/qualification/overview", response_model=list[QualificationQueueItem],
                  summary="ICP qualification across companies",
                  description="Each company with research state, latest run status, latest AI assessment summary and "
                              "latest reviewer decision (shown separately; never merged into the AI result).")
def overview(db: Session = Depends(get_db)) -> list[QualificationQueueItem]:
    return service.queue(db)
