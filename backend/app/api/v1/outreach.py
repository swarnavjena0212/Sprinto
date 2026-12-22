"""Outreach review endpoints (Part 8). Only two endpoints send email, both on an explicit confirmation:
POST /outreach/drafts/{id}/send-test (to the team's own test addresses) and POST /outreach/drafts/{id}/send
(to the prospect; refused while OUTREACH_SEND_MODE is test_only)."""

import uuid

from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.discovery.runner import get_runner
from app.models.enums import OutreachStatus
from app.outreach.sender import get_sender_factory
from app.qualification.llm import get_llm_provider_factory
from app.schemas.common import ErrorResponse
from app.schemas.outreach import (
    ActorIn,
    ApproveIn,
    CompareOut,
    DraftDetailOut,
    EligibleItem,
    GenerateIn,
    InsightsOut,
    DraftLoopOut,
    LearningsOut,
    OutreachConfigOut,
    OutreachRunOut,
    OverviewOut,
    QueueOut,
    RejectIn,
    SaveVersionIn,
    SendIn,
    SendTestIn,
)
from app.contacts.hunter import get_hunter_client_factory
from app.services import outreach as service
from app.services.companies import ensure_company_exists

router = APIRouter(tags=["outreach-review"])
_404 = {404: {"model": ErrorResponse, "description": "Not found"}}
_409 = {409: {"model": ErrorResponse, "description": "Not allowed in the draft's current status, or stale version"}}


@router.post("/companies/{company_id}/outreach/drafts/generate", response_model=OutreachRunOut,
             status_code=status.HTTP_202_ACCEPTED, summary="Generate an AI email draft",
             responses={**_404, 409: {"model": ErrorResponse, "description": "Company not ICP-qualified, no "
                                      "reviewer-selected contact, or a drafting run is in progress"},
                        503: {"model": ErrorResponse, "description": "Gemini is not configured"}},
             description="Writes a first email to the reviewer-selected decision-maker from stored evidence "
                         "(ICP assessment, buying signals, contact). First, when `HUNTER_API_KEY` is set, Hunter.io finds the "
                         "recipient's professional address (if none is stored) and verifies it; the result is "
                         "recorded on the draft. Runs in the background; poll "
                         "`GET /companies/{id}/outreach/drafting`. The draft appears in the review queue as "
                         "*awaiting review*. Nothing is sent.")
def generate(company_id: uuid.UUID, body: GenerateIn | None = Body(default=None), db: Session = Depends(get_db),
             runner=Depends(get_runner), provider_factory=Depends(get_llm_provider_factory),
             hunter_factory=Depends(get_hunter_client_factory)) -> OutreachRunOut:
    body = body or GenerateIn()
    return service.start_drafting(db, company_id, runner=runner, provider_factory=provider_factory,
                                  contact_id=body.contact_id, requested_by=body.requested_by,
                                  hunter_factory=hunter_factory, instructions=body.instructions)


@router.get("/companies/{company_id}/outreach/drafting", response_model=OutreachRunOut | None,
            summary="Latest drafting run", responses=_404)
def drafting(company_id: uuid.UUID, db: Session = Depends(get_db)) -> OutreachRunOut | None:
    ensure_company_exists(db, company_id)
    return service.latest_run(db, company_id)


@router.get("/companies/{company_id}/outreach/drafts", response_model=QueueOut, summary="A company's drafts",
            responses=_404)
def company_drafts(company_id: uuid.UUID, db: Session = Depends(get_db)) -> QueueOut:
    ensure_company_exists(db, company_id)
    return service.queue(db, company_id=company_id)


@router.get("/outreach/drafts", response_model=QueueOut, summary="Email review queue",
            description="All drafts, newest first. Filter by `status`; `q` searches company, domain, contact "
                        "name, title and email. `counts` are per status before filtering.")
def drafts(status_: OutreachStatus | None = Query(default=None, alias="status"),
           q: str | None = Query(default=None, max_length=200), db: Session = Depends(get_db)) -> QueueOut:
    return service.queue(db, status=status_, q=q)


@router.get("/outreach/overview", response_model=OverviewOut, summary="Outreach review counts")
def overview(db: Session = Depends(get_db)) -> OverviewOut:
    return service.overview(db)


@router.get("/outreach/eligible", response_model=list[EligibleItem], summary="Companies ready for drafting",
            description="ICP-qualified companies whose decision-maker a reviewer approved or selected.")
def eligible(db: Session = Depends(get_db)) -> list[EligibleItem]:
    return service.eligible(db)


@router.get("/outreach/config", response_model=OutreachConfigOut, summary="AI, sending and scoring setup",
            description="Whether drafting (Gemini) and sending (SMTP) are configured — never the keys — and the "
                        "current disagreement methodology with its weights.")
def config() -> OutreachConfigOut:
    return service.config()


@router.get("/outreach/drafts/{draft_id}", response_model=DraftDetailOut, summary="Review workspace data",
            responses=_404)
def draft(draft_id: uuid.UUID, db: Session = Depends(get_db)) -> DraftDetailOut:
    return service.detail(db, draft_id)


@router.post("/outreach/drafts/{draft_id}/start-review", response_model=DraftDetailOut,
             summary="Mark a draft as in review", responses=_404,
             description="Awaiting review → in review. Has no effect in any other status.")
def start_review(draft_id: uuid.UUID, body: ActorIn | None = Body(default=None),
                 db: Session = Depends(get_db)) -> DraftDetailOut:
    return service.start_review(db, draft_id, (body or ActorIn()).actor)


@router.post("/outreach/drafts/{draft_id}/versions", response_model=DraftDetailOut, status_code=201,
             summary="Save an edited version", responses={**_404, **_409, 422: {"model": ErrorResponse,
                                                                              "description": "No changes"}},
             description="Stores a new version (the AI original is never modified) and computes its "
                         "disagreement score against the original. Editing an approved draft withdraws the "
                         "approval.")
def save_version(draft_id: uuid.UUID, body: SaveVersionIn, db: Session = Depends(get_db)) -> DraftDetailOut:
    return service.save_version(db, draft_id, subject=body.subject, body=body.body, edited_by=body.edited_by,
                                note=body.note, base_version_id=body.base_version_id)


@router.get("/outreach/drafts/{draft_id}/compare", response_model=CompareOut, summary="Original vs edited",
            responses={**_404, 409: {"model": ErrorResponse, "description": "Not edited yet"}},
            description="Word-level and sentence-level differences computed from the texts (difflib). "
                        "Defaults to the latest version.")
def compare(draft_id: uuid.UUID, version_id: uuid.UUID | None = None, db: Session = Depends(get_db)) -> CompareOut:
    return service.compare(db, draft_id, version_id)


@router.get("/outreach/drafts/{draft_id}/loop", response_model=DraftLoopOut, summary="This draft in the feedback loop",
            responses=_404,
            description="The learnings this draft was given (with relevance and matching ICP fields), what each of "
                        "its own send or reject decisions taught (delta and captured changes), and which later "
                        "drafts were given those lessons.")
def draft_loop(draft_id: uuid.UUID, db: Session = Depends(get_db)) -> DraftLoopOut:
    return service.draft_loop(db, draft_id)


@router.post("/outreach/drafts/{draft_id}/approve", response_model=DraftDetailOut, summary="Mark ready to send",
             responses={**_404, **_409}, description="Approves one version (null = the AI original).")
def approve(draft_id: uuid.UUID, body: ApproveIn, db: Session = Depends(get_db)) -> DraftDetailOut:
    return service.approve(db, draft_id, version_id=body.version_id, approved_by=body.approved_by,
                           comment=body.comment)


@router.post("/outreach/drafts/{draft_id}/reject", response_model=DraftDetailOut, summary="Reject a draft",
             responses={**_404, **_409})
def reject(draft_id: uuid.UUID, body: RejectIn, db: Session = Depends(get_db)) -> DraftDetailOut:
    return service.reject(db, draft_id, rejected_by=body.rejected_by, reason=body.reason)


@router.post("/outreach/drafts/{draft_id}/reopen", response_model=DraftDetailOut, summary="Reopen a rejected draft",
             responses={**_404, **_409})
def reopen(draft_id: uuid.UUID, body: ActorIn | None = Body(default=None),
           db: Session = Depends(get_db)) -> DraftDetailOut:
    body = body or ActorIn()
    return service.reopen(db, draft_id, actor=body.actor, comment=body.comment)


@router.post("/outreach/drafts/{draft_id}/send", response_model=DraftDetailOut, summary="Send the approved email",
             responses={**_404, 409: {"model": ErrorResponse, "description": "Not approved, stale version, no or "
                                      "invalid address, not confirmed, or already sent"},
                        503: {"model": ErrorResponse, "description": "SMTP is not configured"}},
             description="Sends the approved version to the draft's recipient over SMTP. Requires "
                         "`confirm: true` and the approved `version_id`. Every attempt is recorded; a failed "
                         "attempt leaves the draft *failed* and can be retried. A draft is delivered at most once.")
def send(draft_id: uuid.UUID, body: SendIn, db: Session = Depends(get_db),
         sender_factory=Depends(get_sender_factory)) -> DraftDetailOut:
    return service.send(db, draft_id, version_id=body.version_id, confirm=body.confirm, sent_by=body.sent_by,
                        sender_factory=sender_factory)


@router.post("/outreach/drafts/{draft_id}/send-test", response_model=DraftDetailOut,
             summary="Send the email to your own test address",
             responses={**_404, 409: {"model": ErrorResponse, "description": "Already sent or rejected, stale "
                                      "version, or not confirmed"},
                        422: {"model": ErrorResponse, "description": "Not one of OUTREACH_TEST_RECIPIENTS"},
                        503: {"model": ErrorResponse, "description": "Sending is not configured"}},
             description="Sends the subject and body on screen to one of the team's own test addresses — never to "
                         "the company. Changed text is first saved and scored as a new version; that version is "
                         "approved and the draft is marked sent. What was sent gets a deterministic quality "
                         "score (quality-v2: magnitude and number of changes).")
def send_test(draft_id: uuid.UUID, body: SendTestIn, db: Session = Depends(get_db),
              sender_factory=Depends(get_sender_factory)) -> DraftDetailOut:
    return service.send_test(db, draft_id, subject=body.subject, body=body.body,
                             base_version_id=body.base_version_id, to=body.to, confirm=body.confirm,
                             sent_by=body.sent_by, sender_factory=sender_factory)


@router.get("/outreach/insights", response_model=InsightsOut, summary="Disagreement by week and sent-email scores",
            description="Disagreement per week and kind of person (0 = sent as written, the version's "
                        "disagreement score when edited, 100 = rejected; shown once a row has 3 emails), and every "
                        "sent email with its quality score.")
def insights(db: Session = Depends(get_db)) -> InsightsOut:
    return service.insights(db)


@router.get("/outreach/learnings", response_model=LearningsOut, summary="Feedback loop: what drafts learned",
            description="Live count per loop stage (Act, Signal, Capture, Store, Retrieve, Apply) and the stored "
                        "learnings, newest first: the decision, delta score, ICP snapshot, and the captured hook, "
                        "angle, CTA, subject and length changes.")
def learnings(db: Session = Depends(get_db)) -> LearningsOut:
    return service.learnings(db)
