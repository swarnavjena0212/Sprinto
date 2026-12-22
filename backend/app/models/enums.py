"""Enumerations shared by models and API schemas.

Stored as VARCHAR + CHECK constraint (not native PG enums) so adding a value
is a simple migration instead of an ALTER TYPE.
"""

from enum import StrEnum


class FundingStage(StrEnum):
    SEED = "seed"
    SERIES_A = "series_a"
    SERIES_B = "series_b"
    SERIES_C = "series_c"
    SERIES_D_PLUS = "series_d_plus"
    UNKNOWN = "unknown"


class WorkflowStatus(StrEnum):
    """Where a company is in the pipeline (not whether it is a fit)."""

    NEW = "new"
    QUEUED = "queued"
    RESEARCHING = "researching"
    ASSESSED = "assessed"
    RESEARCHED = "researched"
    NEEDS_REVIEW = "needs_review"
    APPROVED_FOR_OUTREACH = "approved_for_outreach"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class ResearchStatus(StrEnum):
    """How complete the company's website research is (independent of fit)."""

    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"  # some or all pages could not be read — not a verdict on the company


class SourceType(StrEnum):
    RSS_FEED = "rss_feed"
    MANUAL_SUBMISSION = "manual_submission"
    CSV_UPLOAD = "csv_upload"
    API = "api"


class EvidenceCategory(StrEnum):
    COMPANY_PROFILE = "company_profile"
    PRODUCT = "product"
    CUSTOMERS = "customers"
    FUNDING = "funding"
    COMPLIANCE = "compliance"
    SECURITY = "security"
    ENTERPRISE = "enterprise"
    HIRING = "hiring"
    PRICING = "pricing"
    PEOPLE = "people"  # Part 7 — a named person and their role, quoted from a public source
    OTHER = "other"


class EvidenceKind(StrEnum):
    """Observed facts are quoted from a page; inferences are model reasoning."""

    OBSERVED_FACT = "observed_fact"
    RULE_INFERENCE = "rule_inference"  # deterministic rule applied to observed text (e.g. keyword → industry)
    AI_INFERENCE = "ai_inference"


class QualificationStatus(StrEnum):
    QUALIFIED = "qualified"
    NOT_QUALIFIED = "not_qualified"
    NEEDS_REVIEW = "needs_review"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class AssessedBy(StrEnum):
    AI_AGENT = "ai_agent"
    HUMAN = "human"
    RULE = "rule"


class SignalCategory(StrEnum):
    """Part 6 buying-signal categories (replaces the Part 1 placeholders)."""

    SECURITY_COMPLIANCE_HIRING = "security_compliance_hiring"
    ENTERPRISE_EXPANSION = "enterprise_expansion"
    COMPLIANCE_INITIATIVE = "compliance_initiative"
    SECURITY_TEAM_DEVELOPMENT = "security_team_development"
    FUNDING_GROWTH = "funding_growth"  # contextual, not direct evidence of compliance demand
    OTHER = "other"


class SignalStatus(StrEnum):
    CONFIRMED_OBSERVATION = "confirmed_observation"  # stated directly in the source evidence
    REASONABLE_INFERENCE = "reasonable_inference"  # supported by evidence, but interpreted
    NEEDS_REVIEW = "needs_review"
    REJECTED_CANDIDATE = "rejected_candidate"  # kept for transparency, never shown as a signal


class ObservationType(StrEnum):
    DIRECT = "direct_observation"
    INFERENCE = "inference"


class ComplianceStage(StrEnum):
    """For compliance initiatives — these are not equivalent."""

    ACHIEVED = "achieved"
    IN_PROGRESS = "in_progress"
    GENERAL_POSITIONING = "general_positioning"


class Freshness(StrEnum):
    FRESH = "fresh"
    RECENT = "recent"
    AGING = "aging"
    STALE = "stale"
    UNKNOWN = "unknown"  # no publication date — never invented


class SourceStatus(StrEnum):
    RETRIEVED = "retrieved"
    NO_RESULTS = "no_results"  # source reachable, nothing for this company
    NOT_FOUND = "not_found"
    ROBOTS_DISALLOWED = "robots_disallowed"
    BLOCKED = "blocked"
    LOGIN_REQUIRED = "login_required"
    NOT_ACCESSIBLE = "not_accessible"  # needs an account, licence or paid API — not attempted
    FAILED = "failed"


class SignalStrength(StrEnum):
    STRONG = "strong"
    MODERATE = "moderate"
    WEAK = "weak"


class EmailVerificationStatus(StrEnum):
    """Result of a verification provider check — never inferred from the fact that an address was found."""

    NOT_CHECKED = "not_checked"  # an address exists but no verification has been run
    VERIFIED = "verified"  # provider status "valid"
    INVALID = "invalid"  # provider status "invalid"
    ACCEPT_ALL = "accept_all"  # server accepts every address; deliverability cannot be confirmed
    UNKNOWN = "unknown"  # provider could not decide (also webmail / disposable — raw status kept)
    UNAVAILABLE = "unavailable"  # no professional address could be found or kept


class ProviderStatus(StrEnum):
    """Outcome of one external provider request (Hunter.io)."""

    SUCCESS = "success"
    NOT_FOUND = "not_found"
    RATE_LIMITED = "rate_limited"
    QUOTA_EXCEEDED = "quota_exceeded"
    REFUSED = "refused"  # e.g. 451: the person asked the provider to stop processing their data
    FAILED = "failed"
    PENDING = "pending"  # verification still running at the provider (202)


class RoleRelevance(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ResponsibilityAlignment(StrEnum):
    """Public evidence that the person owns or influences security / compliance work."""

    STRONG = "strong"
    MODERATE = "moderate"
    WEAK = "weak"
    UNKNOWN = "unknown"


class ResponsibilityBasis(StrEnum):
    """How the responsibility was established. Only `stated` is a sourced statement of ownership."""

    STATED = "stated"  # the source says this person is responsible for security/compliance
    TITLE = "title"  # inferred from the job title alone
    CONTEXT = "context"  # inferred from company context (size, no dedicated security function)


class ContactRecommendation(StrEnum):
    RECOMMENDED = "recommended"
    ALTERNATIVE = "alternative"
    NOT_RELEVANT = "not_relevant"


class ContactReviewStatus(StrEnum):
    """The reviewer's verdict on a contact. The AI recommendation on the contact row is never changed."""

    APPROVED = "approved"  # approved the AI-recommended contact
    SELECTED = "selected"  # chose this person instead of the AI recommendation
    REJECTED = "rejected"


class ExecutionStatus(StrEnum):
    """Per-company discovery run."""

    QUEUED = "queued"
    FETCHING_WEBSITE = "fetching_website"
    EXTRACTING_INFORMATION = "extracting_information"
    SAVING_RECORDS = "saving_records"
    ASSESSING = "assessing"  # ICP qualification run (Part 5)
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self in TERMINAL_EXECUTION_STATUSES


TERMINAL_EXECUTION_STATUSES = frozenset(
    {ExecutionStatus.COMPLETED, ExecutionStatus.PARTIALLY_COMPLETED, ExecutionStatus.FAILED, ExecutionStatus.CANCELLED}
)


class BatchStatus(StrEnum):
    SUBMITTED = "submitted"
    VALIDATING = "validating"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"


class BatchItemOutcome(StrEnum):
    CREATED = "created"  # new company, research queued
    REQUEUED = "requeued"  # existing company with incomplete research, queued again
    ALREADY_EXISTS = "already_exists"  # existing company, research already complete
    DUPLICATE_IN_BATCH = "duplicate_in_batch"
    INVALID = "invalid"
    BLANK = "blank"  # empty CSV row, reported rather than dropped


class RetrievalStatus(StrEnum):
    RETRIEVED = "retrieved"
    FAILED = "failed"  # network error, timeout, HTTP error
    BLOCKED = "blocked"  # 401/403/429, CAPTCHA or anti-bot page — never bypassed
    ROBOTS_DISALLOWED = "robots_disallowed"
    NOT_HTML = "not_html"
    TOO_LARGE = "too_large"
    OFF_DOMAIN = "off_domain"  # redirected to another website
    LOGIN_REQUIRED = "login_required"
    UNSAFE_ADDRESS = "unsafe_address"  # resolves to a private/loopback address


class PageType(StrEnum):
    HOMEPAGE = "homepage"
    ABOUT = "about"
    PRODUCT = "product"
    SOLUTIONS = "solutions"
    CUSTOMERS = "customers"
    INDUSTRIES = "industries"
    SECURITY = "security"
    TRUST = "trust"
    CAREERS = "careers"
    NEWS = "news"
    PRICING = "pricing"


class FieldStatus(StrEnum):
    OBSERVED = "observed"  # value stated on the page
    DERIVED = "derived"  # deterministic rule over observed text
    NOT_AVAILABLE = "not_available"


class ExtractionMethod(StrEnum):
    META_TAG = "meta_tag"
    OPEN_GRAPH = "open_graph"
    JSON_LD = "json_ld"
    HTML_TITLE = "html_title"
    HTML_HEADING = "html_heading"
    PAGE_TEXT = "page_text"
    TEXT_PATTERN = "text_pattern"
    KEYWORD_RULE = "keyword_rule"
    NONE = "none"


class Confidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class DecisionType(StrEnum):
    STATUS_CHANGE = "status_change"
    QUALIFICATION_OVERRIDE = "qualification_override"
    APPROVE_OUTREACH = "approve_outreach"
    REJECT_COMPANY = "reject_company"
    REQUEST_RESEARCH = "request_research"
    # Part 5 — a reviewer's response to an AI ICP assessment (QUALIFICATION_OVERRIDE = reject it).
    ACCEPT_RECOMMENDATION = "accept_recommendation"
    MARK_FOR_REVIEW = "mark_for_review"
    # Part 6 — a reviewer's response to an AI-classified buying signal.
    CONFIRM_SIGNAL = "confirm_signal"
    REJECT_SIGNAL = "reject_signal"
    MARK_SIGNAL_FOR_REVIEW = "mark_signal_for_review"
    # Part 7 — a reviewer's response to contact discovery.
    APPROVE_CONTACT = "approve_contact"
    SELECT_CONTACT = "select_contact"
    REJECT_CONTACT = "reject_contact"
    MARK_CONTACTS_INCOMPLETE = "mark_contacts_incomplete"


class DimensionStatus(StrEnum):
    """How well one ICP dimension fits. `unknown` means no usable evidence — never a negative."""

    STRONG = "strong"
    MODERATE = "moderate"
    WEAK = "weak"
    NOT_FIT = "not_fit"
    UNKNOWN = "unknown"


class IcpDimension(StrEnum):
    BUSINESS_MODEL_FIT = "business_model_fit"
    COMPANY_STAGE = "company_stage"
    ENTERPRISE_ORIENTATION = "enterprise_orientation"
    COMPLIANCE_RELEVANCE = "compliance_relevance"


# ----------------------------------------------------------------------------- Part 8 — outreach review


class OutreachStatus(StrEnum):
    """Review status of one AI-generated email draft. Nothing is ever sent without a human Send action."""

    AWAITING_REVIEW = "awaiting_review"
    IN_REVIEW = "in_review"
    EDITED = "edited"
    READY_TO_SEND = "ready_to_send"
    SENT = "sent"
    FAILED = "failed"  # the last send attempt failed; can be retried
    REJECTED = "rejected"


class OutreachEventType(StrEnum):
    """Append-only history of a draft."""

    GENERATED = "generated"
    REVIEW_STARTED = "review_started"
    EDITED = "edited"
    SCORED = "scored"
    APPROVED = "approved"  # marked ready to send (approves one specific version)
    REJECTED = "rejected"
    REOPENED = "reopened"
    SEND_ATTEMPTED = "send_attempted"
    SENT = "sent"
    SEND_FAILED = "send_failed"


class SendStatus(StrEnum):
    SENT = "sent"
    FAILED = "failed"


class QualityScoreStatus(StrEnum):
    SCORED = "scored"
    FAILED = "failed"


class ThreadStage(StrEnum):
    """Where a prospect conversation is. Sequence 1 = send and wait; Sequence 2 = schedule the call."""

    AWAITING_REPLY = "awaiting_reply"  # Sequence 1: cold email sent
    TIMES_OFFERED = "times_offered"  # Sequence 2: 2-3 times sent, waiting for a pick
    BOOKED = "booked"  # final: meeting booked, invite sent
    NOT_INTERESTED = "not_interested"  # final
    NO_REPLY = "no_reply"  # final: Sequence 1 window passed
    HANDED_OFF = "handed_off"  # final: the Growth Lead takes over
    SUPERSEDED = "superseded"  # final: a later send of the same draft replaced this conversation


class ThreadEventKind(StrEnum):
    EMAIL_OUT = "email_out"
    EMAIL_IN = "email_in"
    CLASSIFIED = "classified"
    CALENDAR_CHECKED = "calendar_checked"
    MEETING_BOOKED = "meeting_booked"
    CRM_UPDATED = "crm_updated"
    HANDED_OFF = "handed_off"
    TIMED_OUT = "timed_out"
    ENDED = "ended"
    ERROR = "error"


class PipelineStage(StrEnum):
    """The CRM stage of a company, written by the agent's update_crm step."""

    CONTACTED = "contacted"
    INTERESTED = "interested"
    MEETING_BOOKED = "meeting_booked"
    NOT_INTERESTED = "not_interested"
    NO_REPLY = "no_reply"
    NEEDS_FOLLOW_UP = "needs_follow_up"


class LearningDecision(StrEnum):
    """What the Growth Lead did with a draft, as captured by the feedback loop."""

    SENT_AS_WRITTEN = "sent_as_written"
    EDITED = "edited"
    REJECTED = "rejected"


class MeetingStatus(StrEnum):
    SCHEDULED = "scheduled"
    CANCELLED = "cancelled"


class RescheduleStatus(StrEnum):
    """A client email read for a meeting. Only `pending` rows wait for the Growth Lead."""

    PENDING = "pending"  # the client asked to move the meeting; waiting for accept / ignore
    ACCEPTED = "accepted"  # the meeting's new time was set from this request
    IGNORED = "ignored"  # the Growth Lead chose not to apply it
    NO_REQUEST = "no_request"  # read, but it does not ask to change the time


class RunStatus(StrEnum):
    """The automatic run (find 20 companies, keep the best 3, draft their emails)."""

    RUNNING = "running"
    READY = "ready"  # the drafts wait for the Growth Lead
    FAILED = "failed"


class RunStep(StrEnum):
    FIND = "find"
    RESEARCH = "research"
    FIT = "fit"
    CONTACTS = "contacts"
    DRAFTS = "drafts"
    REVIEW = "review"


class PreviewStatus(StrEnum):
    SENT = "sent"
    FAILED = "failed"


class FeedbackChannel(StrEnum):
    EMAIL = "email"
    WEBSITE = "website"


class FeedbackAction(StrEnum):
    APPROVE = "approve"
    CHANGE = "change"
    UNCLEAR = "unclear"
