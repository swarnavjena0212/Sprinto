import type { Tone } from "@/lib/labels";
import type {
  BatchStatus,
  DisagreementScore,
  EntryOutcome,
  ExecutionStatus,
  FieldStatus,
  FundingStage,
  OutreachEventType,
  OutreachStatus,
  ResearchStatus,
  RetrievalStatus,
  WorkflowStatus,
} from "./types";

export const WORKFLOW_META: Record<WorkflowStatus, { label: string; tone: Tone; hint: string }> = {
  new: {
    label: "New",
    tone: "info",
    hint: "Recorded; research has not started.",
  },
  queued: {
    label: "Queued",
    tone: "info",
    hint: "Waiting for the research workflow.",
  },
  researching: {
    label: "Researching",
    tone: "info",
    hint: "Website research running.",
  },
  researched: {
    label: "Researched",
    tone: "positive",
    hint: "Company website researched; not yet qualified.",
  },
  assessed: {
    label: "Assessed",
    tone: "positive",
    hint: "ICP assessment recorded.",
  },
  needs_review: {
    label: "Needs review",
    tone: "warning",
    hint: "Waiting for a human decision.",
  },
  approved_for_outreach: {
    label: "Approved",
    tone: "positive",
    hint: "Approved for outreach by a reviewer.",
  },
  rejected: {
    label: "Rejected",
    tone: "negative",
    hint: "Rejected by a reviewer.",
  },
  archived: { label: "Archived", tone: "neutral", hint: "No longer active." },
};

export const WORKFLOW_STATUSES = Object.keys(WORKFLOW_META) as WorkflowStatus[];

export const FUNDING_LABEL: Record<FundingStage, string> = {
  seed: "Seed",
  series_a: "Series A",
  series_b: "Series B",
  series_c: "Series C",
  series_d_plus: "Series D+",
  unknown: "Unknown",
};

export const OUTCOME_META: Record<EntryOutcome, { label: string; tone: Tone }> = {
  created: { label: "New — queued", tone: "positive" },
  requeued: { label: "Existing — queued", tone: "info" },
  already_exists: { label: "Already in workspace", tone: "neutral" },
  duplicate_in_batch: { label: "Duplicate", tone: "warning" },
  invalid: { label: "Invalid", tone: "negative" },
  blank: { label: "Blank row", tone: "warning" },
};

export const BATCH_META: Record<BatchStatus, { label: string; tone: Tone }> = {
  submitted: { label: "Submitted", tone: "info" },
  validating: { label: "Validating", tone: "info" },
  queued: { label: "Queued", tone: "info" },
  processing: { label: "Processing", tone: "info" },
  completed: { label: "Completed", tone: "positive" },
  partially_completed: { label: "Partially completed", tone: "warning" },
  failed: { label: "Failed", tone: "negative" },
};

/** The stages a company moves through, in order. Labels match the brief's workflow states. */
export const EXECUTION_META: Record<
  ExecutionStatus,
  { label: string; tone: Tone; active: boolean }
> = {
  queued: { label: "Queued", tone: "neutral", active: true },
  fetching_website: { label: "Fetching website", tone: "info", active: true },
  extracting_information: {
    label: "Extracting information",
    tone: "info",
    active: true,
  },
  saving_records: { label: "Saving records", tone: "info", active: true },
  assessing: { label: "AI analysing", tone: "info", active: true },
  completed: { label: "Completed", tone: "positive", active: false },
  partially_completed: {
    label: "Partially completed",
    tone: "warning",
    active: false,
  },
  failed: { label: "Failed", tone: "negative", active: false },
  cancelled: { label: "Cancelled", tone: "neutral", active: false },
};

export const LIVE_RESEARCH_META: Record<ResearchStatus, { label: string; tone: Tone }> = {
  not_started: { label: "Not researched", tone: "neutral" },
  in_progress: { label: "Research in progress", tone: "info" },
  complete: { label: "Research complete", tone: "positive" },
  incomplete: { label: "Research incomplete", tone: "warning" },
};

export const RETRIEVAL_META: Record<RetrievalStatus, { label: string; tone: Tone }> = {
  retrieved: { label: "Retrieved", tone: "positive" },
  failed: { label: "Failed", tone: "negative" },
  blocked: { label: "Blocked by site", tone: "negative" },
  robots_disallowed: { label: "robots.txt disallows", tone: "warning" },
  not_html: { label: "Not a web page", tone: "warning" },
  too_large: { label: "Too large", tone: "warning" },
  off_domain: { label: "Redirected off-site", tone: "warning" },
  login_required: { label: "Login required", tone: "warning" },
  unsafe_address: { label: "Private address", tone: "negative" },
};

export const FIELD_STATUS_META: Record<FieldStatus, { label: string; tone: Tone; hint: string }> = {
  observed: {
    label: "Observed",
    tone: "positive",
    hint: "Stated on the company's own page.",
  },
  derived: {
    label: "Derived",
    tone: "info",
    hint: "Fixed keyword rule applied to page text — an interpretation, not a stated fact.",
  },
  not_available: {
    label: "Not available",
    tone: "neutral",
    hint: "No reliable source found.",
  },
};

export const FIELD_LABEL: Record<string, string> = {
  name: "Company name",
  website: "Website",
  description: "Description",
  product_or_service: "Product / service",
  industry: "Industry",
  business_model: "Business model",
  target_customers: "Target customers",
  geographic_market: "Geographic market",
  company_size: "Company size",
  funding_stage: "Funding stage",
};

// ---- Part 5 / Part 6 ----

export const QUALIFICATION_META: Record<
  import("./types").QualificationStatus,
  { label: string; tone: Tone; hint: string }
> = {
  qualified: {
    label: "Qualified",
    tone: "positive",
    hint: "Fits Sprinto's ICP on the evidence found.",
  },
  not_qualified: { label: "Not qualified", tone: "negative", hint: "Evidence shows a poor fit." },
  needs_review: {
    label: "Needs review",
    tone: "warning",
    hint: "Mixed or conflicting evidence — a person should decide.",
  },
  insufficient_evidence: {
    label: "Insufficient evidence",
    tone: "neutral",
    hint: "Not enough public information to judge. Not a negative.",
  },
};

export const CONFIDENCE_META: Record<import("./types").Confidence, { label: string; tone: Tone }> =
  {
    high: { label: "High confidence", tone: "positive" },
    medium: { label: "Medium confidence", tone: "warning" },
    low: { label: "Low confidence", tone: "neutral" },
  };

export const DIMENSION_LABEL: Record<import("./types").IcpDimensionKey, string> = {
  business_model_fit: "Business model fit",
  company_stage: "Company stage",
  enterprise_orientation: "Enterprise orientation",
  compliance_relevance: "Compliance relevance",
};

export const DIMENSION_STATUS_META: Record<
  import("./types").DimensionStatus,
  { label: string; tone: Tone; bar: string; width: string }
> = {
  strong: { label: "Strong", tone: "positive", bar: "bg-emerald-500", width: "w-full" },
  moderate: { label: "Moderate", tone: "info", bar: "bg-indigo-500", width: "w-2/3" },
  weak: { label: "Weak", tone: "warning", bar: "bg-amber-500", width: "w-1/3" },
  not_fit: { label: "Not a fit", tone: "negative", bar: "bg-rose-500", width: "w-1/12" },
  unknown: { label: "Unknown", tone: "neutral", bar: "bg-slate-300", width: "w-0" },
};

export const SIGNAL_CATEGORY_META: Record<
  import("./types").SignalCategory,
  { label: string; color: string }
> = {
  security_compliance_hiring: {
    label: "Security & compliance hiring",
    color: "bg-violet-100 text-violet-800",
  },
  enterprise_expansion: { label: "Enterprise expansion", color: "bg-sky-100 text-sky-800" },
  compliance_initiative: {
    label: "Compliance initiative",
    color: "bg-emerald-100 text-emerald-800",
  },
  security_team_development: {
    label: "Security team development",
    color: "bg-indigo-100 text-indigo-800",
  },
  funding_growth: { label: "Funding & growth", color: "bg-amber-100 text-amber-800" },
  other: { label: "Other", color: "bg-slate-100 text-slate-700" },
};

export const SIGNAL_STATUS_META: Record<
  import("./types").SignalStatus,
  { label: string; tone: Tone }
> = {
  confirmed_observation: { label: "Confirmed observation", tone: "positive" },
  reasonable_inference: { label: "Reasonable inference", tone: "info" },
  needs_review: { label: "Needs review", tone: "warning" },
  rejected_candidate: { label: "Rejected", tone: "negative" },
};

export const FRESHNESS_META: Record<import("./types").Freshness, { label: string; tone: Tone }> = {
  fresh: { label: "Fresh", tone: "positive" },
  recent: { label: "Recent", tone: "info" },
  aging: { label: "Aging", tone: "warning" },
  stale: { label: "Stale", tone: "neutral" },
  unknown: { label: "Date unknown", tone: "neutral" },
};

export const COMPLIANCE_STAGE_LABEL = {
  achieved: "Certification already achieved",
  in_progress: "Certification being pursued",
  general_positioning: "General security positioning",
} as const;

export const SOURCE_STATUS_META: Record<
  import("./types").SourceRetrieval["status"],
  { label: string; tone: Tone }
> = {
  retrieved: { label: "Retrieved", tone: "positive" },
  no_results: { label: "Nothing found", tone: "neutral" },
  not_found: { label: "Not found", tone: "neutral" },
  robots_disallowed: { label: "robots.txt disallows", tone: "warning" },
  blocked: { label: "Blocked", tone: "warning" },
  login_required: { label: "Login required", tone: "warning" },
  not_accessible: { label: "Not accessible", tone: "neutral" },
  failed: { label: "Failed", tone: "negative" },
};

// ---- Contact intelligence (Part 7) ----

export const EMAIL_STATUS_META: Record<
  import("./types").EmailVerificationStatus,
  { label: string; tone: Tone; hint: string }
> = {
  verified: {
    label: "Verified",
    tone: "positive",
    hint: "Hunter.io's verifier reported the address as valid.",
  },
  invalid: {
    label: "Invalid",
    tone: "negative",
    hint: "The verifier reported the address as invalid.",
  },
  accept_all: {
    label: "Accept-all",
    tone: "warning",
    hint: "The mail server accepts every address, so deliverability cannot be confirmed.",
  },
  unknown: {
    label: "Unknown",
    tone: "warning",
    hint: "The verifier could not decide (raw provider status is shown).",
  },
  unavailable: {
    label: "Unavailable",
    tone: "neutral",
    hint: "No professional address was found or kept for this person.",
  },
  not_checked: {
    label: "Not verified",
    tone: "neutral",
    hint: "An address may exist, but no verification has been run.",
  },
};

export const ROLE_RELEVANCE_META: Record<
  import("./types").RoleRelevance,
  { label: string; tone: Tone }
> = {
  high: { label: "High relevance", tone: "positive" },
  medium: { label: "Medium relevance", tone: "info" },
  low: { label: "Low relevance", tone: "neutral" },
};

export const ALIGNMENT_META: Record<
  import("./types").ResponsibilityAlignment,
  { label: string; tone: Tone }
> = {
  strong: { label: "Strong", tone: "positive" },
  moderate: { label: "Moderate", tone: "info" },
  weak: { label: "Weak", tone: "warning" },
  unknown: { label: "Unknown", tone: "neutral" },
};

export const BASIS_LABEL: Record<import("./types").ResponsibilityBasis, string> = {
  stated: "stated in a public source",
  title: "inferred from the job title",
  context: "inferred from company context",
};

export const RECOMMENDATION_META: Record<
  import("./types").ContactRecommendation,
  { label: string; tone: Tone }
> = {
  recommended: { label: "Recommended", tone: "positive" },
  alternative: { label: "Alternative", tone: "info" },
  not_relevant: { label: "Lower relevance", tone: "neutral" },
};

export const CONTACT_REVIEW_META: Record<
  import("./types").ContactReviewStatus,
  { label: string; tone: Tone }
> = {
  approved: { label: "Approved by reviewer", tone: "positive" },
  selected: { label: "Selected by reviewer", tone: "positive" },
  rejected: { label: "Rejected by reviewer", tone: "negative" },
};

export const ROLE_GROUP_LABEL: Record<string, string> = {
  security_compliance_leadership: "Security & compliance leadership",
  technical_leadership: "Technical leadership",
  other_stakeholder: "Other stakeholder",
  executive: "Executive",
  other: "Other",
};

export const CONTACT_SOURCE_LABEL: Record<string, string> = {
  company_website: "Company website",
  company_newsroom: "Company announcement",
  hunter_domain_search: "Hunter.io",
  hunter_email_finder: "Hunter.io email finder",
};

export const DISCOVERY_STATUS_LABEL: Record<string, string> = {
  not_started: "Not started",
  running: "Running",
  completed: "Completed",
  partially_completed: "Partially completed",
  failed: "Failed",
  no_contacts_found: "No decision-maker found",
  marked_incomplete: "Marked incomplete by reviewer",
};

// ---------------------------------------------------------------------------- Part 8 — outreach review

export const OUTREACH_STATUS_META: Record<OutreachStatus, { label: string; tone: Tone }> = {
  awaiting_review: { label: "Awaiting Review", tone: "warning" },
  in_review: { label: "In Review", tone: "info" },
  edited: { label: "Edited", tone: "info" },
  ready_to_send: { label: "Ready to Send", tone: "positive" },
  sent: { label: "Sent", tone: "positive" },
  failed: { label: "Failed", tone: "negative" },
  rejected: { label: "Rejected", tone: "neutral" },
};

export const OUTREACH_STATUS_ORDER: OutreachStatus[] = [
  "awaiting_review",
  "in_review",
  "edited",
  "ready_to_send",
  "sent",
  "failed",
  "rejected",
];

/** Disagreement levels describe how much a human changed — not how good the AI was. */
export const DISAGREEMENT_LEVEL_META: Record<
  DisagreementScore["level"],
  { label: string; tone: Tone }
> = {
  none: { label: "No intervention", tone: "neutral" },
  light: { label: "Light", tone: "positive" },
  moderate: { label: "Moderate", tone: "info" },
  substantial: { label: "Substantial", tone: "warning" },
  heavy: { label: "Heavy", tone: "negative" },
};

export const OUTREACH_EVENT_LABEL: Record<OutreachEventType, string> = {
  generated: "AI draft generated",
  review_started: "Review started",
  edited: "Edited version saved",
  scored: "Disagreement scored",
  approved: "Approved — ready to send",
  rejected: "Rejected",
  reopened: "Reopened",
  send_attempted: "Send attempted",
  sent: "Sent",
  send_failed: "Send failed",
};
