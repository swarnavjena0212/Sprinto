"""Buying-signal intelligence endpoints (Part 6)."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.discovery.runner import get_runner
from app.models.enums import SignalCategory
from app.qualification.llm import get_llm_provider_factory
from app.schemas.common import ErrorResponse
from app.schemas.signals import SignalDetailOut, SignalOut, SignalRunOut, SignalsOverviewOut
from app.services import signals as service
from app.services.companies import ensure_company_exists

router = APIRouter(tags=["buying-signals"])
_START_ERRORS = {
    404: {"model": ErrorResponse, "description": "Company not found"},
    409: {"model": ErrorResponse, "description": "No ICP assessment yet, already analysed (use refresh), or a run "
                                                 "is in progress"},
    503: {"model": ErrorResponse, "description": "Gemini is not configured (GEMINI_API_KEY missing)"},
}


def get_fetcher_pool_factory():
    """Dependency so tests can route all source traffic to fixtures."""
    return service.default_fetcher_pool


def get_signal_adapters():
    return None  # default adapters


@router.post("/companies/{company_id}/signals/analyze", response_model=SignalRunOut,
             status_code=status.HTTP_202_ACCEPTED, summary="Start buying-signal analysis", responses=_START_ERRORS,
             description="Researches public sources (company newsroom/blog/careers/security pages, linked "
                         "Greenhouse/Lever/Ashby boards, Google News RSS, TechCrunch), extracts candidate signals, "
                         "has Gemini classify them, validates evidence and scores them. Runs in the background; poll "
                         "`GET /signals/analysis`.")
def analyze(company_id: uuid.UUID, db: Session = Depends(get_db), runner=Depends(get_runner),
            provider_factory=Depends(get_llm_provider_factory), pool_factory=Depends(get_fetcher_pool_factory),
            adapters=Depends(get_signal_adapters)) -> SignalRunOut:
    return service.start(db, company_id, runner=runner, provider_factory=provider_factory, pool_factory=pool_factory,
                         refresh=False, adapters=adapters)


@router.post("/companies/{company_id}/signals/refresh", response_model=SignalRunOut,
             status_code=status.HTTP_202_ACCEPTED, summary="Refresh public signal research", responses=_START_ERRORS,
             description="Runs the research again. Existing signals are kept; an event already recorded from the "
                         "same source is not duplicated (its `last_seen_at` is updated).")
def refresh(company_id: uuid.UUID, db: Session = Depends(get_db), runner=Depends(get_runner),
            provider_factory=Depends(get_llm_provider_factory), pool_factory=Depends(get_fetcher_pool_factory),
            adapters=Depends(get_signal_adapters)) -> SignalRunOut:
    return service.start(db, company_id, runner=runner, provider_factory=provider_factory, pool_factory=pool_factory,
                         refresh=True, adapters=adapters)


@router.get("/companies/{company_id}/signals/analysis", response_model=SignalRunOut | None,
            summary="Latest signal analysis run", description="Status, every source attempted (including "
            "inaccessible ones and why), and the run summary. `null` if never run.")
def analysis(company_id: uuid.UUID, db: Session = Depends(get_db)) -> SignalRunOut | None:
    ensure_company_exists(db, company_id)
    return service.latest_run(db, company_id)


@router.get("/companies/{company_id}/signals", response_model=list[SignalOut], summary="Company signal timeline",
            description="Newest publication date first; signals with an unknown date follow. Rejected candidates "
                        "are hidden unless `include_rejected=true`.")
def signals(company_id: uuid.UUID, category: SignalCategory | None = Query(default=None),
            include_rejected: bool = False, db: Session = Depends(get_db)) -> list[SignalOut]:
    ensure_company_exists(db, company_id)
    return service.list_signals(db, company_id, category=category.value if category else None,
                                include_rejected=include_rejected)


@router.get("/companies/{company_id}/signals/{signal_id}", response_model=SignalDetailOut,
            summary="One signal with its evidence and reviews",
            responses={404: {"model": ErrorResponse, "description": "Not found"}})
def signal(company_id: uuid.UUID, signal_id: uuid.UUID, db: Session = Depends(get_db)) -> SignalDetailOut:
    ensure_company_exists(db, company_id)
    return service.get_signal(db, company_id, signal_id)


@router.get("/signals/overview", response_model=SignalsOverviewOut, summary="Signals across companies",
            description="Totals, per-company summary (ICP status shown alongside, never combined), and recent "
                        "signals. Optional category filter.")
def overview(category: SignalCategory | None = Query(default=None), db: Session = Depends(get_db)) -> SignalsOverviewOut:
    return service.overview(db, category=category.value if category else None)
