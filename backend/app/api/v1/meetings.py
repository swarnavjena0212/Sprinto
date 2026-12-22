"""Meetings endpoints. Replies are only read (Resend receiving inbox); a time change applies only on accept."""

import uuid

from fastapi import APIRouter, Body, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.meetings.mailbox import get_mailbox_factory
from app.qualification.llm import get_llm_provider_factory
from app.schemas.common import ErrorResponse
from app.schemas.meetings import CheckRepliesOut, DecideIn, MeetingIn, MeetingOut, MeetingsOut
from app.services import meetings as service

router = APIRouter(tags=["meetings"])
_404 = {404: {"model": ErrorResponse, "description": "Not found"}}
_503 = {503: {"model": ErrorResponse, "description": "Gmail or Gemini is not configured"}}


@router.get("/meetings", response_model=MeetingsOut, summary="Booked meetings")
def list_meetings(db: Session = Depends(get_db)) -> MeetingsOut:
    return service.list_meetings(db)


@router.post("/meetings", response_model=MeetingOut, status_code=status.HTTP_201_CREATED, summary="Book a meeting",
             responses={**_404, 409: {"model": ErrorResponse, "description": "The contact has no email address"}})
def book(data: MeetingIn, db: Session = Depends(get_db)) -> MeetingOut:
    return service.book(db, data)


@router.post("/meetings/check-replies", response_model=CheckRepliesOut, summary="Read replies from Gmail",
             responses=_503, description="For every upcoming meeting, reads the person's emails received since "
             "it was booked (read-only) and asks Gemini whether each one asks to move the meeting. Requests are "
             "stored as pending; nothing changes until you accept one.")
def check_all(db: Session = Depends(get_db), mailbox_factory=Depends(get_mailbox_factory),
              provider_factory=Depends(get_llm_provider_factory)) -> CheckRepliesOut:
    return service.check_replies(db, mailbox_factory=mailbox_factory, provider_factory=provider_factory)


@router.post("/meetings/{meeting_id}/check-replies", response_model=CheckRepliesOut,
             summary="Read one meeting's replies from Gmail", responses={**_404, **_503})
def check_one(meeting_id: uuid.UUID, db: Session = Depends(get_db), mailbox_factory=Depends(get_mailbox_factory),
              provider_factory=Depends(get_llm_provider_factory)) -> CheckRepliesOut:
    return service.check_replies(db, mailbox_factory=mailbox_factory, provider_factory=provider_factory,
                                 meeting_id=meeting_id)


@router.post("/meetings/requests/{request_id}/accept", response_model=MeetingOut,
             summary="Apply a requested new time", responses={**_404, 409: {"model": ErrorResponse}})
def accept(request_id: uuid.UUID, data: DecideIn = Body(default_factory=DecideIn),
           db: Session = Depends(get_db)) -> MeetingOut:
    return service.accept(db, request_id, data.decided_by)


@router.post("/meetings/requests/{request_id}/ignore", response_model=MeetingOut,
             summary="Keep the current time", responses={**_404, 409: {"model": ErrorResponse}})
def ignore(request_id: uuid.UUID, data: DecideIn = Body(default_factory=DecideIn),
           db: Session = Depends(get_db)) -> MeetingOut:
    return service.ignore(db, request_id, data.decided_by)
