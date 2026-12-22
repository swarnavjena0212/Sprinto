"""Decision-maker discovery and contact intelligence endpoints (Part 7)."""

import uuid

from fastapi import APIRouter, Body, Depends, status
from sqlalchemy.orm import Session

from app.api.v1.signals import get_fetcher_pool_factory
from app.contacts.hunter import get_hunter_client_factory
from app.core.database import get_db
from app.discovery.runner import get_runner
from app.qualification.llm import get_llm_provider_factory
from app.schemas.common import ErrorResponse
from app.schemas.contacts import (
    ContactDetailOut,
    ContactOut,
    ContactsOverviewOut,
    RecommendationOut,
    VerifyEmailIn,
)
from app.schemas.signals import SignalRunOut
from app.services import contacts as service
from app.services.companies import ensure_company_exists

router = APIRouter(tags=["contact-intelligence"])
_NOT_FOUND = {404: {"model": ErrorResponse, "description": "Not found"}}
_EMAIL_ERRORS = {
    404: {"model": ErrorResponse, "description": "Contact not found"},
    409: {"model": ErrorResponse, "description": "The contact has no email address (verify only)"},
    429: {"model": ErrorResponse, "description": "Hunter.io rate limit reached"},
    502: {"model": ErrorResponse, "description": "Hunter.io failed, quota exhausted or result still pending; nothing "
                                                 "changed"},
    503: {"model": ErrorResponse, "description": "Hunter.io is not configured (HUNTER_API_KEY missing)"},
}


def get_contact_adapters_factory():
    """Dependency so tests can replace the people sources; None = default adapters."""
    return None


def _session_factory(runner=Depends(get_runner)):
    return runner.session_factory


@router.post("/companies/{company_id}/contacts/discover", response_model=SignalRunOut,
             status_code=status.HTTP_202_ACCEPTED, summary="Start decision-maker discovery",
             responses={404: _NOT_FOUND[404], 409: {"model": ErrorResponse, "description": "Not ICP-qualified, or a run "
                                                    "is in progress"}},
             description="Reads the company's public leadership/team/about pages and newsroom, Hunter.io's Domain "
                         "Search when configured, ranks people by role relevance, responsibility evidence, company "
                         "context and evidence quality, finds and verifies professional emails when Hunter.io is "
                         "configured, and stores the result. Runs in the background; poll "
                         "`GET /contacts/discovery`. Works without Gemini or Hunter.io (recorded in the run). "
                         "Buying signals are used as context but are not required. Never sends email.")
def discover(company_id: uuid.UUID, db: Session = Depends(get_db), runner=Depends(get_runner),
             provider_factory=Depends(get_llm_provider_factory), pool_factory=Depends(get_fetcher_pool_factory),
             hunter_factory=Depends(get_hunter_client_factory),
             adapters_factory=Depends(get_contact_adapters_factory)) -> SignalRunOut:
    return service.start(db, company_id, runner=runner, provider_factory=provider_factory, pool_factory=pool_factory,
                         hunter_factory=hunter_factory, adapters_factory=adapters_factory)


@router.get("/companies/{company_id}/contacts/discovery", response_model=SignalRunOut | None,
            summary="Latest contact discovery run", responses=_NOT_FOUND,
            description="Status, every source attempted (including ones not accessible, and why), departments "
                        "considered, ranking snapshot, AI interpretation status and every Hunter.io request. `null` "
                        "if never run.")
def discovery(company_id: uuid.UUID, db: Session = Depends(get_db)) -> SignalRunOut | None:
    ensure_company_exists(db, company_id)
    return service.latest_run(db, company_id)


@router.get("/companies/{company_id}/contacts/recommended", response_model=RecommendationOut,
            summary="Recommended contact and why", responses=_NOT_FOUND,
            description="The reviewer's chosen contact if any, otherwise the top-ranked contact (unless the reviewer "
                        "rejected it); the ranking's own pick; the other candidates; discovery status; missing "
                        "information. A recommendation identifies a likely stakeholder, not a confirmed budget owner.")
def recommended(company_id: uuid.UUID, db: Session = Depends(get_db)) -> RecommendationOut:
    ensure_company_exists(db, company_id)
    return service.recommendation(db, company_id)


@router.get("/companies/{company_id}/contacts", response_model=list[ContactOut], summary="Discovered contacts",
            responses=_NOT_FOUND, description="Ranked; people no longer listed follow. Each carries its latest reviewer "
                                              "verdict (`review_status`).")
def contacts(company_id: uuid.UUID, include_rejected: bool = True, db: Session = Depends(get_db)) -> list[ContactOut]:
    ensure_company_exists(db, company_id)
    return service.list_contacts(db, company_id, include_rejected=include_rejected)


@router.get("/companies/{company_id}/contacts/{contact_id}", response_model=ContactDetailOut,
            summary="One contact with evidence, history and reviews", responses=_NOT_FOUND)
def contact(company_id: uuid.UUID, contact_id: uuid.UUID, db: Session = Depends(get_db)) -> ContactDetailOut:
    ensure_company_exists(db, company_id)
    return service.get_contact(db, company_id, contact_id)


@router.post("/contacts/{contact_id}/verify-email", response_model=ContactDetailOut, summary="Verify a contact's email",
             responses=_EMAIL_ERRORS,
             description="Calls Hunter.io Email Verifier and stores its status as returned (valid → verified, invalid, "
                         "accept_all, unknown). A result from the last `HUNTER_CACHE_DAYS` is reused unless "
                         "`force` is true.")
def verify_email(contact_id: uuid.UUID, body: VerifyEmailIn | None = Body(default=None), db: Session = Depends(get_db),
                 session_factory=Depends(_session_factory),
                 hunter_factory=Depends(get_hunter_client_factory)) -> ContactDetailOut:
    return service.verify_email(db, session_factory, contact_id, hunter_factory=hunter_factory,
                                force=bool(body and body.force))


@router.post("/contacts/{contact_id}/find-email", response_model=ContactDetailOut,
             summary="Discover a contact's professional email", responses=_EMAIL_ERRORS,
             description="*Added beyond the Part 7 endpoint list* so email discovery can be run for one person (e.g. "
                         "an alternative the reviewer selected). Calls Hunter.io Email Finder; only an address Hunter "
                         "found on a public page and on the company's domain is stored. Does not verify it.")
def find_email(contact_id: uuid.UUID, db: Session = Depends(get_db), session_factory=Depends(_session_factory),
               hunter_factory=Depends(get_hunter_client_factory)) -> ContactDetailOut:
    return service.find_email(db, session_factory, contact_id, hunter_factory=hunter_factory)


@router.get("/contacts/overview", response_model=ContactsOverviewOut, summary="Contacts across companies")
def overview(db: Session = Depends(get_db)) -> ContactsOverviewOut:
    return service.overview(db)
