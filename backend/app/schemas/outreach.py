"""Outreach review (Part 8) API models."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.models.enums import EmailVerificationStatus, OutreachEventType, OutreachStatus, SendStatus
from app.schemas.common import ApiModel
from app.schemas.qualification import AgentRunOut

Action = Literal["start_review", "edit", "approve", "reject", "send", "reopen"]


class OutreachRunOut(AgentRunOut):
    details: dict


class GenerateIn(ApiModel):
    contact_id: uuid.UUID | None = Field(default=None, description="Must be the reviewer-selected contact; "
                                         "defaults to it.")
    requested_by: str = Field(default="Growth Lead", min_length=1, max_length=120)
    instructions: str | None = Field(default=None, max_length=500,
                                     description="Optional: what Gemini should do differently for this draft "
                                                 "(e.g. 'Shorter and friendlier'). Style only; never new facts.")


class ScoreOut(ApiModel):
    id: uuid.UUID
    version_id: uuid.UUID
    score: int
    level: str
    methodology_version: str
    weights: dict[str, float]
    breakdown: dict
    computed_at: datetime


class VersionOut(ApiModel):
    id: uuid.UUID
    version_number: int
    subject: str
    body: str
    edited_by: str
    note: str | None
    created_at: datetime
    score: ScoreOut | None = None


class SendOut(ApiModel):
    id: uuid.UUID
    version_id: uuid.UUID | None
    to_email: str
    from_email: str
    subject: str
    body: str
    status: SendStatus
    provider: str
    message_id: str | None
    error: str | None
    sent_by: str
    is_test: bool = False
    attempted_at: datetime


class QualityCriterionOut(ApiModel):
    key: str
    label: str
    points: int
    max_points: int
    graded_by: Literal["gemini", "measured"]
    reason: str
    weight: float | None = None
    details: dict = {}


class QualityScoreOut(ApiModel):
    id: uuid.UUID
    send_id: uuid.UUID
    rubric_version: str
    status: Literal["scored", "failed"]
    score: int | None
    criteria: list[QualityCriterionOut]
    # Before / changes / after, frozen with the score (empty for scores written before migration 0008).
    comparison: dict = {}
    provider: str | None
    model_name: str | None
    error: str | None
    created_at: datetime


class EventOut(ApiModel):
    id: uuid.UUID
    event_type: OutreachEventType
    actor: str
    from_status: OutreachStatus | None
    to_status: OutreachStatus | None
    version_id: uuid.UUID | None
    send_id: uuid.UUID | None
    comment: str | None
    details: dict
    created_at: datetime


class Recipient(ApiModel):
    contact_id: uuid.UUID
    name: str
    title: str | None
    email: str | None
    email_status: EmailVerificationStatus | None
    # The contact's address now, if it changed after the draft was written (the draft keeps its snapshot).
    current_email: str | None = None


class OriginalDraft(ApiModel):
    subject: str
    body: str
    generated_at: datetime
    provider: str
    model_name: str
    prompt_version: str
    instructions: str | None = None


class CurrentContent(ApiModel):
    version_id: uuid.UUID | None
    version_number: int  # 0 = the AI original
    subject: str
    body: str


class DraftQueueItem(ApiModel):
    id: uuid.UUID
    company_id: uuid.UUID
    company_name: str
    domain: str
    contact_id: uuid.UUID
    contact_name: str
    contact_title: str | None
    recipient_email: str | None
    recipient_email_status: EmailVerificationStatus | None
    subject: str
    created_at: datetime
    updated_at: datetime
    status: OutreachStatus
    versions: int
    disagreement_score: int | None
    disagreement_level: str | None
    actions: list[Action]


class QueueOut(ApiModel):
    items: list[DraftQueueItem]
    total: int
    counts: dict[str, int]


class SendingConfig(ApiModel):
    configured: bool
    reason: str | None
    from_email: str | None
    provider: str | None = None
    mode: Literal["test_only", "prospect"] = "test_only"
    test_recipients: list[str] = []


class ReviewRounds(ApiModel):
    """Scored test sends of one draft (review rounds) and the most allowed."""
    used: int
    max: int


class DraftDetailOut(ApiModel):
    id: uuid.UUID
    company_id: uuid.UUID
    company_name: str
    domain: str
    recipient: Recipient
    original: OriginalDraft
    generation_details: dict
    status: OutreachStatus
    current: CurrentContent
    versions: list[VersionOut]
    latest_score: ScoreOut | None
    approved_version_id: uuid.UUID | None
    approved_version_number: int | None
    approved_at: datetime | None
    approved_by: str | None
    sends: list[SendOut]
    quality_scores: list[QualityScoreOut] = []
    events: list[EventOut]
    actions: list[Action]
    sending: SendingConfig
    review_rounds: ReviewRounds
    created_at: datetime
    updated_at: datetime


class SaveVersionIn(ApiModel):
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20000)
    edited_by: str = Field(default="Growth Lead", min_length=1, max_length=120)
    note: str | None = Field(default=None, max_length=2000)
    base_version_id: uuid.UUID | None = Field(
        default=None, description="The version the edit started from (null = the original). A stale value is "
                                  "rejected with 409 so two editors cannot silently overwrite each other.")


class ApproveIn(ApiModel):
    version_id: uuid.UUID | None = Field(default=None, description="Version to approve; null = the AI original.")
    approved_by: str = Field(default="Growth Lead", min_length=1, max_length=120)
    comment: str | None = Field(default=None, max_length=2000)


class RejectIn(ApiModel):
    rejected_by: str = Field(default="Growth Lead", min_length=1, max_length=120)
    reason: str = Field(min_length=1, max_length=2000)


class ActorIn(ApiModel):
    actor: str = Field(default="Growth Lead", min_length=1, max_length=120)
    comment: str | None = Field(default=None, max_length=2000)


class SendIn(ApiModel):
    version_id: uuid.UUID | None = Field(description="Must equal the approved version (null = the original).")
    confirm: bool = Field(description="Must be true: the reviewer confirmed this send.")
    sent_by: str = Field(default="Growth Lead", min_length=1, max_length=120)


class SendTestIn(ApiModel):
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20000)
    base_version_id: uuid.UUID | None = Field(
        default=None, description="The version the text started from (null = the original). If the text differs "
                                  "from it, it is saved and scored as a new version first.")
    to: str = Field(min_length=3, max_length=320, description="Must be one of OUTREACH_TEST_RECIPIENTS.")
    confirm: bool = Field(description="Must be true.")
    sent_by: str = Field(default="Growth Lead", min_length=1, max_length=120)


class WeeklyDisagreementRow(ApiModel):
    week_of: str  # ISO date of the Monday
    persona: str
    emails: int
    sent: int
    rejected: int
    disagreement: float | None  # null until the row has `min_emails`
    needs: int  # emails still needed before a number is shown


class EmailHistoryRow(ApiModel):
    number: int
    draft_id: uuid.UUID
    send_id: uuid.UUID
    subject: str
    company_id: uuid.UUID
    company_name: str
    persona: str
    what_you_did: str
    sent_to: str
    is_test: bool
    sent_at: datetime
    disagreement: int
    quality_score: int | None
    quality_status: Literal["scored", "failed", "pending"]


class InsightsOut(ApiModel):
    min_emails: int
    weekly: list[WeeklyDisagreementRow]
    emails: list[EmailHistoryRow]
    first_score: int | None
    latest_score: int | None
    best_score: int | None
    rubric: list[dict]
    quality_method: str


class CapturedChange(ApiModel):
    part: Literal["hook", "angle", "cta", "subject", "length"]
    label: str
    change: str
    amount: float
    before: str | None
    after: str | None
    ask_changed: bool = False


class LearningOut(ApiModel):
    id: uuid.UUID
    draft_id: uuid.UUID
    company_id: uuid.UUID
    company_name: str | None
    decision: Literal["sent_as_written", "edited", "rejected"]
    delta_score: int
    icp: dict
    changes: list[CapturedChange]
    reason: str | None
    is_test: bool
    times_applied: int  # how many later drafts used this learning
    created_at: datetime


class LearningsOut(ApiModel):
    method_version: str
    examples_per_draft: int
    stages: list[dict]  # the loop, stage by stage, with a live count for each
    part_counts: dict[str, int]  # how often each part (hook, angle, ...) was changed
    learnings: list[LearningOut]


class LoopInput(ApiModel):
    """A past learning this draft was given (Retrieve -> Apply)."""
    learning_id: uuid.UUID | None
    draft_id: uuid.UUID | None
    company: str | None
    decision: str
    relevance: float | None
    matched: list[str]
    delta_score: int | None
    changes: list[CapturedChange]
    reason: str | None


class LoopRound(ApiModel):
    """One decision on this draft (Signal -> Capture -> Store)."""
    learning_id: uuid.UUID
    round: int
    decision: Literal["sent_as_written", "edited", "rejected"]
    delta_score: int
    changes: list[CapturedChange]
    reason: str | None
    is_test: bool
    created_at: datetime


class LoopReuse(ApiModel):
    """A later draft that was given one of this draft's learnings."""
    draft_id: uuid.UUID
    company_name: str | None
    round: int
    relevance: float | None
    matched: list[str]
    created_at: datetime


class DraftLoopOut(ApiModel):
    draft_id: uuid.UUID
    learns: bool  # false for hand-written test drafts: the loop leaves them out
    method_version: str
    prompt_version: str
    model_name: str
    generated_at: datetime
    instructions: str | None
    target_icp: dict | None  # null for drafts written before the feedback loop existed
    inputs: list[LoopInput]
    rounds: list[LoopRound]
    reused_by: list[LoopReuse]


class DiffOp(ApiModel):
    op: Literal["equal", "insert", "delete", "replace"]
    a: str
    b: str


class CompareOut(ApiModel):
    draft_id: uuid.UUID
    original_subject: str
    original_body: str
    version_id: uuid.UUID
    version_number: int
    edited_subject: str
    edited_body: str
    subject_diff: list[DiffOp]
    body_diff: list[DiffOp]
    sentences: list[dict]
    sentence_counts: dict[str, int]
    change_counts: dict[str, int | float]
    replaced_phrases: list[dict]
    sections: list[dict]
    score: ScoreOut | None


class EligibleItem(ApiModel):
    company_id: uuid.UUID
    company_name: str
    domain: str
    contact_id: uuid.UUID
    contact_name: str
    contact_title: str | None
    email: str | None
    email_status: EmailVerificationStatus | None
    drafts: int
    latest_draft_id: uuid.UUID | None
    latest_draft_status: OutreachStatus | None
    drafting: OutreachRunOut | None
    # True for a company listed only because it has hand-written test drafts (not written by Gemini).
    is_test: bool = False


class OverviewOut(ApiModel):
    total: int
    counts: dict[str, int]
    awaiting_action: int
    scored: int
    average_score: float | None
    eligible_companies: int


class MethodologyOut(ApiModel):
    version: str
    weights: dict[str, float]
    parameters: dict[str, dict]
    levels: list[dict]
    interpretation: str
    sections_rules_version: str


class OutreachConfigOut(ApiModel):
    ai_configured: bool
    sending: SendingConfig
    methodology: MethodologyOut
    prompt_version: str
