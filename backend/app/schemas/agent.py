"""Reply agent (Outreach to Meeting) API models."""

import uuid
from datetime import datetime

from pydantic import Field

from app.schemas.common import ApiModel


class OfferedSlot(ApiModel):
    label: str
    start: datetime
    minutes: int
    text: str


class ThreadEventOut(ApiModel):
    id: uuid.UUID
    seq: int
    kind: str
    summary: str
    details: dict
    actor: str
    created_at: datetime


class ThreadItem(ApiModel):
    id: uuid.UUID
    draft_id: uuid.UUID
    company_id: uuid.UUID
    company_name: str
    pipeline_stage: str | None
    prospect_name: str
    prospect_email: str
    sequence: int
    stage: str
    slot_rounds: int
    waiting_until: datetime | None
    meeting_id: uuid.UUID | None
    meeting_start: datetime | None
    outcome_note: str | None
    zoho_status: str | None  # synced, pending or failed; null when Zoho is not connected or nothing to copy
    zoho_error: str | None
    is_test: bool
    last_event: str | None
    created_at: datetime
    updated_at: datetime


class ToolCard(ApiModel):
    name: str
    description: str
    retry: dict | None


class ThreadDetail(ThreadItem):
    subject: str
    reply_to: str | None
    offered_slots: list[OfferedSlot]
    state: dict  # the agent's state object
    tools: list[ToolCard]
    events: list[ThreadEventOut]


class AgentConfig(ApiModel):
    replies_configured: bool
    reply_domain: str | None
    setup: str | None
    ai_configured: bool
    poll_seconds: int
    reply_window_hours: int
    slot_window_hours: int
    max_slot_rounds: int
    calendar: dict
    crm: str  # "zoho": stage changes are also copied to Zoho CRM; "app": the app's own record only


class ThreadsOut(ApiModel):
    items: list[ThreadItem]
    counts: dict[str, int]
    config: AgentConfig


class CheckRepliesResult(ApiModel):
    emails_seen: int
    replies_processed: int
    unmatched: int
    timed_out: int
    errors: list[str]
    threads: ThreadsOut


class TakeOverIn(ApiModel):
    actor: str = Field(default="Growth Lead", min_length=1, max_length=120)
    reason: str = Field(default="Taken over by the Growth Lead.", min_length=1, max_length=500)


class CalendarOut(ApiModel):
    timezone: str
    working_hours: str
    workdays: str
    meeting_minutes: int
    next_free: list[OfferedSlot]
