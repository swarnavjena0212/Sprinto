"""Meetings API models."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.common import ApiModel


class MeetingIn(ApiModel):
    """Book a meeting. Give `contact_id` to use a contact's name, title and email, or `person_name` and
    `person_email` for someone entered by hand."""

    start: datetime = Field(description="Start time with a UTC offset, e.g. 2026-12-22T10:30:00+05:30.")
    duration_minutes: int = Field(default=30, ge=5, le=600)
    title: str = Field(default="Intro call", min_length=1, max_length=200)
    company_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    person_name: str | None = Field(default=None, max_length=200)
    person_email: str | None = Field(default=None, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    person_title: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=2000)
    booked_by: str = Field(default="Growth Lead", max_length=120)

    @model_validator(mode="after")
    def _person(self):
        if self.contact_id is None and not (self.person_name and self.person_name.strip() and self.person_email):
            raise ValueError("Choose a contact, or enter the person's name and email.")
        if self.start.tzinfo is None:
            raise ValueError("start needs a UTC offset.")
        return self


class RescheduleOut(ApiModel):
    id: uuid.UUID
    gmail_message_id: str
    email_from: str
    email_subject: str | None
    email_received_at: datetime
    email_excerpt: str | None
    requested_delay_minutes: int | None
    time_before: datetime
    proposed_start: datetime | None
    status: Literal["pending", "accepted", "ignored", "no_request"]
    explanation: str | None
    provider: str
    model_name: str
    decided_by: str | None
    decided_at: datetime | None
    created_at: datetime


class MeetingOut(ApiModel):
    id: uuid.UUID
    company_id: uuid.UUID | None
    company_name: str | None
    contact_id: uuid.UUID | None
    person_name: str
    person_email: str
    person_title: str | None
    title: str
    original_start: datetime
    current_start: datetime
    rescheduled: bool
    duration_minutes: int
    status: Literal["scheduled", "cancelled"]
    booked_by: str
    notes: str | None
    replies_checked_at: datetime | None
    requests: list[RescheduleOut]
    created_at: datetime


class MeetingsOut(ApiModel):
    items: list[MeetingOut]
    replies_configured: bool
    ai_configured: bool
    replies_setup: str | None


class CheckRepliesOut(ApiModel):
    meetings_checked: int
    emails_read: int
    new_requests: int
    errors: list[str]
    meetings: MeetingsOut


class DecideIn(ApiModel):
    decided_by: str = Field(default="Growth Lead", max_length=120)
