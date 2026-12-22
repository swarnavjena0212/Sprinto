"""Reply agent endpoints: prospect conversations after "Send", and running the agent on demand.

The agent also runs by itself every AGENT_POLL_SECONDS. It sends email (the times, the confirmation and invite)
only inside a conversation the Growth Lead started by sending an approved cold email; in test-only mode it
writes only to the team's own test addresses."""

import uuid

from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session, sessionmaker

from app.agent.google_calendar import get_calendar_factory
from app.agent.inbox import get_inbox_factory
from app.agent.zoho import get_zoho_factory
from app.core.database import get_db, get_session_factory
from app.outreach.sender import get_sender_factory
from app.qualification.llm import get_llm_provider_factory
from app.schemas.agent import CalendarOut, CheckRepliesResult, TakeOverIn, ThreadDetail, ThreadsOut
from app.schemas.common import ErrorResponse
from app.services import agent as service

router = APIRouter(tags=["reply agent"])
_404 = {404: {"model": ErrorResponse, "description": "Not found"}}


@router.get("/agent/conversations", response_model=ThreadsOut, summary="Prospect conversations after Send",
            description="Each sent cold email's conversation: sequence (1 = send and wait, 2 = schedule the call), "
                        "stage, follow-up deadline, booked meeting and the CRM stage. Optional `stage` filter.")
def conversations(stage: str | None = None, db: Session = Depends(get_db)) -> ThreadsOut:
    return service.list_threads(db, stage=stage)


@router.get("/agent/conversations/{thread_id}", response_model=ThreadDetail, summary="One conversation",
            responses=_404, description="Everything the agent saw and did, in order: emails in and out, how "
                                        "Gemini sorted each reply, calendar checks, booking and CRM updates.")
def conversation(thread_id: uuid.UUID, db: Session = Depends(get_db)) -> ThreadDetail:
    return service.detail(db, thread_id)


@router.post("/agent/check-replies", response_model=CheckRepliesResult, summary="Run the reply agent now",
             description="Reads new replies from Resend, acts on each (sort, offer times, book, update the CRM), "
                         "then applies the follow-up windows. Without a receiving domain only the windows run; "
                         "the reason is in `errors`.")
def check_replies(db: Session = Depends(get_db), session_factory: sessionmaker = Depends(get_session_factory),
                  inbox_factory=Depends(get_inbox_factory), provider_factory=Depends(get_llm_provider_factory),
                  sender_factory=Depends(get_sender_factory),
                  calendar_factory=Depends(get_calendar_factory),
                  zoho_factory=Depends(get_zoho_factory)) -> CheckRepliesResult:
    return service.check_replies(db, session_factory, inbox_factory=inbox_factory, provider_factory=provider_factory,
                                 sender_factory=sender_factory, calendar_factory=calendar_factory,
                                 zoho_factory=zoho_factory)


@router.post("/agent/conversations/{thread_id}/take-over", response_model=ThreadDetail,
             summary="Take a conversation over from the agent",
             responses={**_404, 409: {"model": ErrorResponse, "description": "Already ended"}})
def take_over(thread_id: uuid.UUID, data: TakeOverIn = Body(default_factory=TakeOverIn),
              db: Session = Depends(get_db)) -> ThreadDetail:
    return service.take_over(db, thread_id, actor=data.actor, reason=data.reason)


@router.get("/agent/calendar", response_model=CalendarOut, summary="The Growth Lead's next free times",
            description="Working hours minus booked meetings and times currently offered to prospects.")
def calendar(db: Session = Depends(get_db)) -> CalendarOut:
    return service.calendar_preview(db)
