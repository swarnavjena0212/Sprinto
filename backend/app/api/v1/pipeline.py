"""The automatic run (Home page) and the draft review loop."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.contacts import get_contact_adapters_factory
from app.api.v1.signals import get_fetcher_pool_factory
from app.contacts.hunter import get_hunter_client_factory
from app.core.database import get_db, get_session_factory
from app.discovery.runner import get_runner
from app.models.enums import FeedbackChannel
from app.outreach import style
from app.outreach.sender import get_sender_factory
from app.qualification.llm import LLMError, get_llm_provider_factory
from app.core.errors import AppError
from app.schemas.common import ErrorResponse
from app.schemas.outreach import DraftDetailOut
from app.schemas.pipeline import EditIn, EditOut, FeedbackIn, FeedbackOut, RunOut, SendFinalIn, StyleOut
from app.services import draft_review
from app.services import outreach as outreach_service
from app.services import pipeline as service

router = APIRouter(tags=["automatic run"])
_409 = {409: {"model": ErrorResponse, "description": "Not possible right now"}}


class RewriteFailedError(AppError):
    status_code = 502
    code = "rewrite_failed"


def _deps(session_factory: sessionmaker = Depends(get_session_factory), runner=Depends(get_runner),
          provider_factory=Depends(get_llm_provider_factory), hunter_factory=Depends(get_hunter_client_factory),
          sender_factory=Depends(get_sender_factory), pool_factory=Depends(get_fetcher_pool_factory),
          adapters_factory=Depends(get_contact_adapters_factory)) -> service.Deps:
    return service.Deps(session_factory=session_factory, fetcher_factory=runner.fetcher_factory,
                        provider_factory=provider_factory, hunter_factory=hunter_factory,
                        sender_factory=sender_factory, pool_factory=pool_factory, adapters_factory=adapters_factory)


@router.get("/runs/latest", response_model=RunOut | None, summary="The latest automatic run and its progress")
def latest(db: Session = Depends(get_db)):
    return service.out(db, service.latest(db))


@router.post("/runs/open", response_model=RunOut | None, summary="The website was opened",
             description="Starts the first run by itself, or continues one a restart interrupted. When a run already "
                         "exists it changes nothing, so refreshing the page costs nothing.")
def open_site(db: Session = Depends(get_db), deps: service.Deps = Depends(_deps),
              launch=Depends(service.get_launcher)):
    return service.out(db, service.open_site(db, deps, launch))


@router.post("/runs/start", response_model=RunOut, status_code=202, summary="Start a new run", responses=_409)
def start(db: Session = Depends(get_db), deps: service.Deps = Depends(_deps), launch=Depends(service.get_launcher)):
    return service.out(db, service.start(db, deps, launch))


@router.post("/runs/retry", response_model=RunOut, status_code=202, summary="Continue a failed run", responses=_409)
def retry(db: Session = Depends(get_db), deps: service.Deps = Depends(_deps), launch=Depends(service.get_launcher)):
    return service.out(db, service.retry(db, deps, launch))


@router.post("/outreach/drafts/{draft_id}/feedback", response_model=FeedbackOut, summary="Say what should change",
             responses=_409, description="Gemini rewrites the draft from the note and saves it as a new version. "
                                         "Nothing is sent.")
def feedback(draft_id: uuid.UUID, body: FeedbackIn, db: Session = Depends(get_db),
             provider_factory=Depends(get_llm_provider_factory), sender_factory=Depends(get_sender_factory)):
    try:
        return draft_review.give_feedback(db, draft_id, body.message, channel=FeedbackChannel.WEBSITE,
                                          provider_factory=provider_factory, sender_factory=sender_factory)
    except LLMError as exc:
        db.rollback()
        raise RewriteFailedError(exc.public_message) from exc


@router.post("/outreach/drafts/{draft_id}/edit", response_model=EditOut, responses=_409,
             summary="Save the Growth Lead's own edit and score it")
def edit(draft_id: uuid.UUID, body: EditIn, db: Session = Depends(get_db)):
    score, times = draft_review.edit(db, draft_id, subject=body.subject, body=body.body, base_version=body.base_version)
    return EditOut(disagreement=score, times_changed=times)


@router.post("/outreach/style/learn", response_model=StyleOut | None,
             summary="Learn the Growth Lead's style from the emails decided on since the last time")
def learn(db: Session = Depends(get_db), provider_factory=Depends(get_llm_provider_factory)):
    guide = style.refresh(db, provider_factory)
    return guide and StyleOut(rules=guide.rules, learned_from=guide.learned_from, updated_at=guide.created_at)


@router.post("/outreach/drafts/{draft_id}/restyle", response_model=RunOut, responses=_409,
             summary="Write an untouched draft again, in the style learned since")
def restyle(draft_id: uuid.UUID, db: Session = Depends(get_db), deps: service.Deps = Depends(_deps)):
    service.write_in_my_style(db, draft_id, deps)
    return service.out(db, service.latest(db))


@router.post("/outreach/drafts/{draft_id}/send-final", response_model=DraftDetailOut,
             summary="Approve the current text and send the final email", responses=_409)
def send_final(draft_id: uuid.UUID, body: SendFinalIn, db: Session = Depends(get_db),
               sender_factory=Depends(get_sender_factory)):
    if not body.confirm:
        raise outreach_service.SendBlockedError("Sending needs an explicit confirmation (confirm: true).")
    return draft_review.send_final(db, draft_id, sent_by=body.sent_by, sender_factory=sender_factory)
