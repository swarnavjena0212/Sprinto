"""API shapes of the automatic run and the draft review loop."""

import uuid
from datetime import datetime

from pydantic import Field

from app.schemas.common import ApiModel


class RunCompany(ApiModel):
    company_id: uuid.UUID
    name: str
    domain: str
    score: int | None
    status: str | None
    read: bool


class RunFeedback(ApiModel):
    action: str
    message: str
    result: str
    channel: str
    at: datetime


class RunChange(ApiModel):
    kind: str = Field(description="asked: what I said, rewritten: the agent did it, edited: I changed the text")
    text: str | None
    at: datetime


class RunProof(ApiModel):
    phrase: str = Field(description="Words of the email, or the person it is written to")
    about: str = Field(description="email or person")
    quote: str = Field(description="The company's own words, as read on its website")
    url: str


class RunTop(ApiModel):
    company_id: uuid.UUID
    name: str
    domain: str
    score: int | None
    why: str | None
    contact_name: str | None
    contact_title: str | None
    email: str | None
    draft_id: uuid.UUID | None
    draft_status: str | None
    version: int
    subject: str | None
    body: str | None
    previews: int
    last_feedback: RunFeedback | None
    disagreement: int | None = Field(description="Out of 10, higher the more it was changed; null until it is changed")
    times_changed: int
    history: list[RunChange] = Field(description="What was asked and changed, newest first")
    proof: list[RunProof] = Field(description="Where each fact in the email comes from")
    in_my_style: bool = Field(description="Written with the learned style")
    can_restyle: bool = Field(description="Untouched, and older than the learned style")


class StyleOut(ApiModel):
    rules: list[str]
    learned_from: int = Field(description="Emails decided on so far")
    updated_at: datetime


class RunOut(ApiModel):
    id: uuid.UUID
    status: str
    step: str
    error: str | None
    notes: list[str]
    started_at: datetime
    completed_at: datetime | None
    target: int
    found: int
    read: int
    checked: int
    style: StyleOut | None
    all_sent: bool
    company_email_set: bool
    companies: list[RunCompany]
    top: list[RunTop]
    earlier: list[RunTop] = Field(description="Top companies of earlier searches, newest search first")


class FeedbackIn(ApiModel):
    message: str = Field(min_length=1, max_length=4000)


class FeedbackOut(ApiModel):
    id: uuid.UUID
    draft_id: uuid.UUID
    action: str
    result: str


class EditIn(ApiModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=8000)
    base_version: int = Field(ge=0, description="The version the edit started from.")


class EditOut(ApiModel):
    disagreement: int
    times_changed: int


class SendFinalIn(ApiModel):
    confirm: bool = Field(description="Must be true: this sends the email.")
    sent_by: str = Field(default="Growth Lead", min_length=1, max_length=120)
