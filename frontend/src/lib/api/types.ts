/**
 * Shapes returned by the FastAPI backend (/api/v1). Kept separate from the
 * demo types in lib/types.ts on purpose: live data and sample data never mix.
 * Source of truth: backend/app/schemas/*.py and docs/API_DOCUMENTATION.md.
 */

export type WorkflowStatus =
  | "new"
  | "queued"
  | "researching"
  | "researched"
  | "assessed"
  | "needs_review"
  | "approved_for_outreach"
  | "rejected"
  | "archived";

export type FundingStage =
  "seed" | "series_a" | "series_b" | "series_c" | "series_d_plus" | "unknown";

export type SourceType = "rss_feed" | "manual_submission" | "csv_upload" | "api";

export type ResearchStatus = "not_started" | "in_progress" | "complete" | "incomplete";

export interface ApiDiscoverySource {
  id: string;
  source_type: SourceType;
  source_url: string | null;
  submitted_url: string | null;
  batch_id: string | null;
  discovery_method: string;
  discovered_at: string;
}

export interface ApiCompany {
  id: string;
  name: string;
  website_url: string;
  domain: string;
  industry: string | null;
  business_model: string | null;
  funding_stage: FundingStage | null;
  description: string | null;
  product_or_service: string | null;
  target_customers: string | null;
  geographic_market: string | null;
  company_size: string | null;
  discovered_at: string;
  workflow_status: WorkflowStatus;
  research_status: ResearchStatus;
  last_researched_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApiCompanyDetail extends ApiCompany {
  discovery_sources: ApiDiscoverySource[];
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export type CompanySort = "-discovered_at" | "discovered_at" | "name" | "-name" | "-updated_at";

export type EntryOutcome =
  "created" | "requeued" | "already_exists" | "duplicate_in_batch" | "invalid" | "blank";

export type BatchStatus =
  | "submitted"
  | "validating"
  | "queued"
  | "processing"
  | "completed"
  | "partially_completed"
  | "failed";

export type ExecutionStatus =
  | "queued"
  | "fetching_website"
  | "extracting_information"
  | "saving_records"
  | "assessing"
  | "completed"
  | "partially_completed"
  | "failed"
  | "cancelled";

export interface DiscoveryEntryResult {
  position: number;
  row_number: number | null;
  input: string;
  outcome: EntryOutcome;
  domain: string | null;
  company_id: string | null;
  execution_id: string | null;
  message: string;
}

export interface DiscoverySummary {
  received: number;
  created: number;
  requeued: number;
  already_exists: number;
  duplicate_in_batch: number;
  invalid: number;
  blank: number;
}

export interface DiscoverySubmissionResult {
  batch_id: string;
  status: BatchStatus;
  summary: DiscoverySummary;
  results: DiscoveryEntryResult[];
  note: string;
}

export interface CompanyProgress {
  execution_id: string;
  company_id: string;
  domain: string;
  name: string;
  status: ExecutionStatus;
  research_status: ResearchStatus;
  started_at: string | null;
  completed_at: string | null;
  pages_selected: number | null;
  pages_retrieved: number | null;
  error_details: string | null;
}

export interface BatchStatusOut {
  id: string;
  status: BatchStatus;
  source_type: SourceType;
  file_name: string | null;
  submitted_at: string;
  completed_at: string | null;
  summary: DiscoverySummary;
  counts: {
    total: number;
    queued: number;
    in_progress: number;
    completed: number;
    partially_completed: number;
    failed: number;
  };
  companies: CompanyProgress[];
}

export interface BatchListItem {
  id: string;
  status: BatchStatus;
  source_type: SourceType;
  file_name: string | null;
  submitted_at: string;
  completed_at: string | null;
  received: number;
}

export interface BatchResultItem extends DiscoveryEntryResult {
  company_name: string | null;
  execution_status: ExecutionStatus | null;
  research_status: ResearchStatus | null;
  unavailable_fields: string[];
  error_details: string | null;
}

export interface BatchResults {
  batch_id: string;
  status: BatchStatus;
  summary: DiscoverySummary;
  items: BatchResultItem[];
}

export type RetrievalStatus =
  | "retrieved"
  | "failed"
  | "blocked"
  | "robots_disallowed"
  | "not_html"
  | "too_large"
  | "off_domain"
  | "login_required"
  | "unsafe_address";

export interface PageRetrieval {
  id: string;
  url: string;
  final_url: string | null;
  page_type: string;
  status: RetrievalStatus;
  http_status: number | null;
  failure_reason: string | null;
  title: string | null;
  retrieved_at: string;
  duration_ms: number | null;
  text_length: number;
}

export type FieldStatus = "observed" | "derived" | "not_available";

export interface FieldExtraction {
  field: string;
  value: string | null;
  status: FieldStatus;
  method: string;
  confidence: "high" | "medium" | "low" | null;
  source_url: string | null;
  excerpt: string | null;
  evidence_id: string | null;
}

export interface CompanyResearch {
  company_id: string;
  research_status: ResearchStatus;
  execution: CompanyProgress | null;
  pages: PageRetrieval[];
  fields: FieldExtraction[];
  unavailable_fields: string[];
}

export interface ApiEvidence {
  id: string;
  company_id: string;
  source_url: string;
  page_title: string | null;
  excerpt: string;
  category: string;
  kind: "observed_fact" | "rule_inference" | "ai_inference";
  collected_at: string;
  source_available: boolean;
  reliability_notes: string | null;
  execution_id: string | null;
  retrieval_id: string | null;
  source_name?: string | null;
  /** null = publication date unknown */
  published_at?: string | null;
}

export type QualificationStatus =
  "qualified" | "not_qualified" | "needs_review" | "insufficient_evidence";
export type Confidence = "high" | "medium" | "low";
export type DimensionStatus = "strong" | "moderate" | "weak" | "not_fit" | "unknown";
export type IcpDimensionKey =
  "business_model_fit" | "company_stage" | "enterprise_orientation" | "compliance_relevance";

export interface AssessmentSummary {
  id: string;
  company_id: string;
  qualification_status: QualificationStatus;
  icp_score: number | null;
  confidence: Confidence | null;
  assessed_by: "ai_agent" | "human" | "rule";
  assessed_at: string;
  model_name: string | null;
  prompt_version: string | null;
  rubric_version: string | null;
}

export interface AssessmentDimension {
  status: DimensionStatus;
  model_status: DimensionStatus | null;
  reasoning: string;
  observed_facts: string[];
  inferences: string[];
  evidence_ids: string[];
  rejected_evidence_ids: string[];
  validation_note: string | null;
}

export interface ApiAssessment extends AssessmentSummary {
  explanation: string;
  dimensions: Partial<Record<IcpDimensionKey, AssessmentDimension>>;
  supporting_reasons: string[];
  missing_information: string[];
  contradictions: string[];
  recommended_action: string | null;
  model_recommendation: QualificationStatus | null;
  scoring_details: {
    weights?: Record<string, number>;
    dimension_points?: Record<string, number | null>;
    evidence_coverage?: number;
    raw_score?: number | null;
    rules_applied?: string[];
    thresholds?: Record<string, number>;
    confidence?: Record<string, string | boolean>;
  };
  validation_issues: { dimension?: string; evidence_id: string | null; reason: string }[];
  llm_metadata: {
    provider?: string;
    model?: string;
    latency_ms?: number;
    usage?: Record<string, number>;
    ignored_instructions?: string[];
  };
  execution_id: string | null;
  supporting_evidence_ids: string[];
  evidence: ApiEvidence[];
  reviews: ApiDecision[];
}

export interface AgentRun {
  id: string;
  company_id: string;
  workflow_name: string;
  status: ExecutionStatus;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  error_details: string | null;
  result_id: string | null;
}

export interface QualificationQueueItem {
  company_id: string;
  company_name: string;
  domain: string;
  research_completed: boolean;
  latest_run_status: ExecutionStatus | null;
  latest_run_error: string | null;
  assessment: AssessmentSummary | null;
  reviewer_decision: string | null;
  reviewer_status: QualificationStatus | null;
}

export type SignalCategory =
  | "security_compliance_hiring"
  | "enterprise_expansion"
  | "compliance_initiative"
  | "security_team_development"
  | "funding_growth"
  | "other";
export type SignalStatus =
  "confirmed_observation" | "reasonable_inference" | "needs_review" | "rejected_candidate";
export type Freshness = "fresh" | "recent" | "aging" | "stale" | "unknown";

export interface ApiSignal {
  id: string;
  company_id: string;
  category: SignalCategory;
  description: string;
  /** AI classification as produced; never changed by a reviewer. */
  status: SignalStatus;
  observation_type: "direct_observation" | "inference" | null;
  compliance_stage: "achieved" | "in_progress" | "general_positioning" | null;
  relevance_explanation: string | null;
  uncertainty: string | null;
  contradictions: string[];
  /** Observed signal strength 0–100 — not a purchase probability. */
  signal_score: number | null;
  strength: "strong" | "moderate" | "weak";
  score_components: {
    components?: Record<string, number>;
    weights?: Record<string, number>;
    raw_score?: number;
    note?: string;
  };
  scoring_version: string | null;
  scored_at: string | null;
  confidence: Confidence | null;
  published_at: string | null;
  published_date_source: string | null;
  retrieved_at: string | null;
  freshness_at_detection: Freshness | null;
  freshness: Freshness;
  source_name: string | null;
  source_url: string | null;
  model_name: string | null;
  prompt_version: string | null;
  execution_id: string | null;
  detected_at: string;
  last_seen_at: string | null;
  evidence_id: string | null;
  evidence_ids: string[];
  review: ApiDecision | null;
  effective_status: SignalStatus;
}

export interface ApiSignalDetail extends ApiSignal {
  evidence: ApiEvidence[];
  reviews: ApiDecision[];
}

export interface SourceRetrieval {
  source_name: string;
  source_url: string | null;
  status:
    | "retrieved"
    | "no_results"
    | "not_found"
    | "robots_disallowed"
    | "blocked"
    | "login_required"
    | "not_accessible"
    | "failed";
  http_status: number | null;
  failure_reason: string | null;
  items_found: number;
  retrieved_at: string;
  duration_ms: number | null;
}

export interface SignalRun extends AgentRun {
  details: {
    summary?: string;
    candidates?: number;
    duplicate_items_dropped?: number;
    signals_created?: number;
    signals_seen_again?: number;
    missing_information?: string[];
    validation_issues?: { candidate_id?: string; evidence_id?: string; reason: string }[];
  };
  sources: SourceRetrieval[];
}

export interface CompanySignalSummary {
  company_id: string;
  company_name: string;
  domain: string;
  signals: number;
  fresh_signals: number;
  strongest_score: number | null;
  latest_published_at: string | null;
  needs_review: number;
  icp_status: QualificationStatus | null;
  icp_score: number | null;
}

export interface SignalsOverview {
  total_signals: number;
  fresh_signals: number;
  high_strength_signals: number;
  signals_requiring_review: number;
  companies_with_recent_activity: number;
  companies_analysed: number;
  by_category: Partial<Record<SignalCategory, number>>;
  companies: CompanySignalSummary[];
  recent_signals: ApiSignal[];
}

export interface ApiDecision {
  id: string;
  company_id: string;
  decision_type: string;
  previous_status: WorkflowStatus | null;
  new_status: WorkflowStatus | null;
  reviewer: string;
  comments: string | null;
  decided_at: string;
  assessment_id?: string | null;
  qualification_status?: QualificationStatus | null;
  signal_id?: string | null;
  signal_status?: SignalStatus | null;
  contact_id?: string | null;
  contact_status?: ContactReviewStatus | null;
}

export interface DecisionCreate {
  decision_type: string;
  reviewer: string;
  comments?: string;
  new_status?: WorkflowStatus;
  assessment_id?: string;
  qualification_status?: QualificationStatus;
  signal_id?: string;
  contact_id?: string;
}

export interface ApiHealth {
  status: "ok" | "degraded";
  backend: string;
  database: "ok" | "unavailable";
  version: string;
  time: string;
}

// ---- Contact intelligence (Part 7) ----

export type EmailVerificationStatus =
  "not_checked" | "verified" | "invalid" | "accept_all" | "unknown" | "unavailable";
export type RoleRelevance = "high" | "medium" | "low";
export type ResponsibilityAlignment = "strong" | "moderate" | "weak" | "unknown";
export type ResponsibilityBasis = "stated" | "title" | "context";
export type ContactRecommendation = "recommended" | "alternative" | "not_relevant";
export type ContactReviewStatus = "approved" | "selected" | "rejected";

export interface ContactResponsibility {
  statement: string;
  evidence_ids: string[];
  basis: string;
}

export interface ApiContact {
  id: string;
  company_id: string;
  full_name: string;
  job_title: string | null;
  department: string | null;
  profile_url: string | null;
  source_name: string | null;
  source_url: string | null;
  discovered_at: string;
  last_seen_at: string | null;
  still_listed: boolean;
  is_outdated: boolean;
  role_key: string | null;
  role_group: string | null;
  role_relevance: RoleRelevance | null;
  role_relevance_score: number | null;
  responsibility_alignment: ResponsibilityAlignment | null;
  responsibility_basis: ResponsibilityBasis | null;
  responsibilities: ContactResponsibility[];
  company_context_score: number | null;
  evidence_quality_score: number | null;
  contact_confidence: Confidence | null;
  overall_score: number | null;
  rank: number | null;
  recommendation: ContactRecommendation | null;
  selection_reason: string | null;
  uncertainties: string[];
  conflicts: string[];
  score_components: {
    components?: Record<string, number>;
    weights?: Record<string, number>;
    note?: string;
    interpretation?: { reasoning?: string; rejected_evidence_ids?: string[] } | null;
  };
  scoring_version: string | null;
  interpretation_status: string | null;
  model_name: string | null;
  prompt_version: string | null;
  evaluated_at: string | null;
  email: string | null;
  email_source: string | null;
  email_provenance: string | null;
  email_provider_score: number | null;
  email_discovered_at: string | null;
  email_discovery_note: string | null;
  email_verification_status: EmailVerificationStatus;
  email_verification_provider: string | null;
  email_provider_status: string | null;
  email_verification_score: number | null;
  email_verified_at: string | null;
  evidence_ids: string[];
  review_status: ContactReviewStatus | null;
  review: ApiDecision | null;
}

export interface ContactObservation {
  id: string;
  source_name: string;
  source_url: string | null;
  job_title: string | null;
  excerpt: string | null;
  published_at: string | null;
  last_confirmed_at: string | null;
  observed_at: string;
}

export interface EnrichmentRequest {
  id: string;
  provider: string;
  operation: string;
  status: string;
  http_status: number | null;
  requested_at: string;
  error: string | null;
}

export interface ApiContactDetail extends ApiContact {
  evidence: ApiEvidence[];
  observations: ContactObservation[];
  reviews: ApiDecision[];
  enrichment_requests: EnrichmentRequest[];
}

export interface RecommendedContact {
  contact_id: string;
  full_name: string;
  job_title: string | null;
  department: string | null;
  role_relevance: RoleRelevance | null;
  responsibility_alignment: ResponsibilityAlignment | null;
  responsibility_basis: ResponsibilityBasis | null;
  responsibilities: ContactResponsibility[];
  confidence: Confidence | null;
  overall_score: number | null;
  selection_reason: string | null;
  uncertainties: string[];
  supporting_evidence_ids: string[];
  email: string | null;
  email_verification_status: EmailVerificationStatus;
  review_status: ContactReviewStatus | null;
}

export interface ContactRecommendationOut {
  company_id: string;
  recommended_contact: RecommendedContact | null;
  recommended_by: "reviewer" | "ranking" | "none";
  ai_recommended_contact: RecommendedContact | null;
  other_candidates: RecommendedContact[];
  contact_discovery_status: string;
  missing_information: string[];
  departments: { department: string; reason: string }[];
  interpretation: {
    status?: string;
    note?: string;
    model?: string;
    suggestion_agrees_with_ranking?: boolean;
  };
  summary: string | null;
  run: SignalRun | null;
}

export interface ContactsOverviewItem {
  company_id: string;
  company_name: string;
  domain: string;
  contacts: number;
  recommended_contact: string | null;
  recommended_title: string | null;
  recommended_by: string;
  verified_emails: number;
  needs_review: number;
  discovery_status: string;
}

export interface ContactsOverview {
  contacts_discovered: number;
  companies_with_contacts: number;
  verified_emails: number;
  contacts_requiring_review: number;
  companies: ContactsOverviewItem[];
}

// ---------------------------------------------------------------------------- Part 8 — outreach review

export type OutreachStatus =
  "awaiting_review" | "in_review" | "edited" | "ready_to_send" | "sent" | "failed" | "rejected";

export type OutreachAction = "start_review" | "edit" | "approve" | "reject" | "send" | "reopen";

export type OutreachEventType =
  | "generated"
  | "review_started"
  | "edited"
  | "scored"
  | "approved"
  | "rejected"
  | "reopened"
  | "send_attempted"
  | "sent"
  | "send_failed";

export interface OutreachRun extends AgentRun {
  details: { draft_id?: string; contact_id?: string; summary?: string; model?: string };
}

export interface ScoreParameter {
  key: "magnitude" | "change_count" | "semantic" | "structural" | "subject";
  label: string;
  value: number;
  weight: number;
  normalized_weight: number;
  contribution: number;
  method: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  details: Record<string, any>;
}

export interface DisagreementScore {
  id: string;
  version_id: string;
  score: number;
  level: "none" | "light" | "moderate" | "substantial" | "heavy";
  methodology_version: string;
  weights: Record<string, number>;
  breakdown: {
    parameters: ScoreParameter[];
    interpretation: string;
    level: { key: string; label: string; explanation: string };
    formula: string;
  };
  computed_at: string;
}

export interface DraftVersion {
  id: string;
  version_number: number;
  subject: string;
  body: string;
  edited_by: string;
  note: string | null;
  created_at: string;
  score: DisagreementScore | null;
}

export interface OutreachSendRow {
  id: string;
  version_id: string | null;
  to_email: string;
  from_email: string;
  subject: string;
  body: string;
  status: "sent" | "failed";
  provider: string;
  message_id: string | null;
  error: string | null;
  sent_by: string;
  is_test: boolean;
  attempted_at: string;
}

export interface QualityCriterion {
  key: string;
  label: string;
  points: number;
  max_points: number;
  graded_by: "gemini" | "measured";
  reason: string;
}

/** Rubric score of a sent email (quality-v1). `failed` = not scored, with the reason. */
export interface EmailQualityScore {
  id: string;
  send_id: string;
  rubric_version: string;
  status: "scored" | "failed";
  score: number | null;
  criteria: QualityCriterion[];
  /** Before / changes / after, frozen with the score. Empty for scores written before it existed. */
  comparison: QualityComparison | Record<string, never>;
  provider: string | null;
  model_name: string | null;
  error: string | null;
  created_at: string;
}

export interface QualityComparison {
  before: { subject: string; body: string };
  after: { subject: string; body: string };
  changes: { subject: DiffOp[]; body: DiffOp[] };
  summary: { changes: number; words_added: number; words_removed: number; unchanged: boolean };
}

export interface OutreachEvent {
  id: string;
  event_type: OutreachEventType;
  actor: string;
  from_status: OutreachStatus | null;
  to_status: OutreachStatus | null;
  version_id: string | null;
  send_id: string | null;
  comment: string | null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  details: Record<string, any>;
  created_at: string;
}

export interface SendingConfig {
  configured: boolean;
  reason: string | null;
  from_email: string | null;
  provider: "resend" | "smtp" | null;
  mode: "test_only" | "prospect";
  test_recipients: string[];
}

export interface DraftQueueItem {
  id: string;
  company_id: string;
  company_name: string;
  domain: string;
  contact_id: string;
  contact_name: string;
  contact_title: string | null;
  recipient_email: string | null;
  recipient_email_status: EmailVerificationStatus | null;
  subject: string;
  created_at: string;
  updated_at: string;
  status: OutreachStatus;
  versions: number;
  disagreement_score: number | null;
  disagreement_level: DisagreementScore["level"] | null;
  actions: OutreachAction[];
}

export interface DraftQueue {
  items: DraftQueueItem[];
  total: number;
  counts: Record<OutreachStatus, number>;
}

export interface CitedEvidence {
  label: string;
  evidence_id: string;
  source_url: string;
  excerpt: string;
}

export interface DraftDetail {
  id: string;
  company_id: string;
  company_name: string;
  domain: string;
  recipient: {
    contact_id: string;
    name: string;
    title: string | null;
    email: string | null;
    email_status: EmailVerificationStatus | null;
    current_email: string | null;
  };
  original: {
    subject: string;
    body: string;
    generated_at: string;
    provider: string;
    model_name: string;
    prompt_version: string;
    instructions: string | null;
  };
  generation_details: {
    cited_evidence?: CitedEvidence[];
    personalization_basis?: string;
    uncertainties?: string[];
    email_lookup?: EmailLookup;
    past_decisions_used?: {
      draft_id: string;
      decision: string;
      company: string | null;
      learning_id?: string;
      relevance?: number;
      matched?: string[];
      parts?: LearningPart[];
    }[];
  };
  status: OutreachStatus;
  current: { version_id: string | null; version_number: number; subject: string; body: string };
  versions: DraftVersion[];
  latest_score: DisagreementScore | null;
  approved_version_id: string | null;
  approved_version_number: number | null;
  approved_at: string | null;
  approved_by: string | null;
  sends: OutreachSendRow[];
  quality_scores: EmailQualityScore[];
  events: OutreachEvent[];
  actions: OutreachAction[];
  sending: SendingConfig;
  /** Scored test sends of this draft, and the most allowed. */
  review_rounds: { used: number; max: number };
  created_at: string;
  updated_at: string;
}

export interface DiffOp {
  op: "equal" | "insert" | "delete" | "replace";
  a: string;
  b: string;
}

export interface SentenceChange {
  kind: "unchanged" | "modified" | "rewritten" | "added" | "removed";
  original: string | null;
  edited: string | null;
  similarity: number;
  moved: boolean;
  diff: DiffOp[];
}

export interface DraftComparison {
  draft_id: string;
  original_subject: string;
  original_body: string;
  version_id: string;
  version_number: number;
  edited_subject: string;
  edited_body: string;
  subject_diff: DiffOp[];
  body_diff: DiffOp[];
  sentences: SentenceChange[];
  sentence_counts: Record<string, number>;
  change_counts: Record<string, number>;
  replaced_phrases: { from: string; to: string }[];
  sections: {
    key: string;
    label: string;
    change: number;
    status: string;
    original: string;
    edited: string;
  }[];
  score: DisagreementScore | null;
}

export interface OutreachEligible {
  company_id: string;
  company_name: string;
  domain: string;
  contact_id: string;
  contact_name: string;
  contact_title: string | null;
  email: string | null;
  email_status: EmailVerificationStatus | null;
  drafts: number;
  latest_draft_id: string | null;
  latest_draft_status: OutreachStatus | null;
  drafting: OutreachRun | null;
  /** Listed only because it has hand-written test drafts (not written by Gemini). */
  is_test: boolean;
}

export interface OutreachOverview {
  total: number;
  counts: Record<OutreachStatus, number>;
  awaiting_action: number;
  scored: number;
  average_score: number | null;
  eligible_companies: number;
}

export interface OutreachConfig {
  ai_configured: boolean;
  sending: SendingConfig;
  prompt_version: string;
  methodology: {
    version: string;
    weights: Record<string, number>;
    parameters: Record<string, { label: string; method: string }>;
    levels: { max: number; key: string; label: string; explanation: string }[];
    interpretation: string;
    sections_rules_version: string;
  };
}

/** Hunter.io lookup run by the drafting job before the recipient was fixed. */
export interface EmailLookup {
  provider: "hunter";
  configured: boolean;
  note?: string;
  email?: string | null;
  verification_status?: string | null;
  steps?: {
    operation: "email_finder" | "email_verifier" | "error";
    outcome: string | null;
    note?: string | null;
    provider_status?: string | null;
  }[];
}

export interface WeeklyDisagreementRow {
  week_of: string;
  persona: string;
  emails: number;
  sent: number;
  rejected: number;
  disagreement: number | null;
  needs: number;
}

export interface EmailHistoryRow {
  number: number;
  draft_id: string;
  send_id: string;
  subject: string;
  company_id: string;
  company_name: string;
  persona: string;
  what_you_did: string;
  sent_to: string;
  is_test: boolean;
  sent_at: string;
  disagreement: number;
  quality_score: number | null;
  quality_status: "scored" | "failed" | "pending";
}

export interface OutreachInsights {
  min_emails: number;
  weekly: WeeklyDisagreementRow[];
  emails: EmailHistoryRow[];
  first_score: number | null;
  latest_score: number | null;
  best_score: number | null;
  rubric: { key: string; label: string; asks: string }[];
  quality_method: string;
}

// ---------------------------------------------------------------------------- Feedback loop

export type LearningPart = "hook" | "angle" | "cta" | "subject" | "length";
export type LearningDecision = "sent_as_written" | "edited" | "rejected";

export interface CapturedChange {
  part: LearningPart;
  label: string;
  change: string;
  amount: number;
  before: string | null;
  after: string | null;
  ask_changed: boolean;
}

export interface OutreachLearning {
  id: string;
  draft_id: string;
  company_id: string;
  company_name: string | null;
  decision: LearningDecision;
  delta_score: number;
  icp: Record<string, string | null>;
  changes: CapturedChange[];
  reason: string | null;
  is_test: boolean;
  times_applied: number;
  created_at: string;
}

export interface OutreachLearnings {
  method_version: string;
  examples_per_draft: number;
  stages: { key: string; label: string; detail: string; count: number }[];
  part_counts: Record<string, number>;
  learnings: OutreachLearning[];
}

export interface DraftLoop {
  draft_id: string;
  learns: boolean;
  method_version: string;
  prompt_version: string;
  model_name: string;
  generated_at: string;
  instructions: string | null;
  target_icp: Record<string, string | null> | null;
  inputs: {
    learning_id: string | null;
    draft_id: string | null;
    company: string | null;
    decision: string;
    relevance: number | null;
    matched: string[];
    delta_score: number | null;
    changes: CapturedChange[];
    reason: string | null;
  }[];
  rounds: {
    learning_id: string;
    round: number;
    decision: LearningDecision;
    delta_score: number;
    changes: CapturedChange[];
    reason: string | null;
    is_test: boolean;
    created_at: string;
  }[];
  reused_by: {
    draft_id: string;
    company_name: string | null;
    round: number;
    relevance: number | null;
    matched: string[];
    created_at: string;
  }[];
}

// ---------------------------------------------------------------------------- Meetings

export type RescheduleStatus = "pending" | "accepted" | "ignored" | "no_request";

/** One client email read from the Resend inbox for a meeting, with the delay Gemini found in it. */
export interface MeetingRequest {
  id: string;
  gmail_message_id: string;
  email_from: string;
  email_subject: string | null;
  email_received_at: string;
  /** Sentence(s) quoted from the email; null when Gemini's quote was not found in it. */
  email_excerpt: string | null;
  requested_delay_minutes: number | null;
  time_before: string;
  proposed_start: string | null;
  status: RescheduleStatus;
  explanation: string | null;
  provider: string;
  model_name: string;
  decided_by: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface Meeting {
  id: string;
  company_id: string | null;
  company_name: string | null;
  contact_id: string | null;
  person_name: string;
  person_email: string;
  person_title: string | null;
  title: string;
  /** The time first booked; never changes. */
  original_start: string;
  /** The time in force, after any accepted change. */
  current_start: string;
  rescheduled: boolean;
  duration_minutes: number;
  status: "scheduled" | "cancelled";
  booked_by: string;
  notes: string | null;
  replies_checked_at: string | null;
  requests: MeetingRequest[];
  created_at: string;
}

export interface MeetingList {
  items: Meeting[];
  replies_configured: boolean;
  ai_configured: boolean;
  replies_setup: string | null;
}

export interface MeetingCreate {
  start: string;
  duration_minutes?: number;
  title?: string;
  contact_id?: string;
  company_id?: string;
  person_name?: string;
  person_email?: string;
  person_title?: string;
  notes?: string;
}

export interface CheckRepliesResult {
  meetings_checked: number;
  emails_read: number;
  new_requests: number;
  errors: string[];
  meetings: MeetingList;
}

// ---------------------------------------------------------------------------- Reply agent (Outreach to Meeting)

export type ThreadStage =
  | "awaiting_reply"
  | "times_offered"
  | "booked"
  | "not_interested"
  | "no_reply"
  | "handed_off"
  | "superseded";

export type PipelineStage =
  "contacted" | "interested" | "meeting_booked" | "not_interested" | "no_reply" | "needs_follow_up";

export type ThreadEventKind =
  | "email_out"
  | "email_in"
  | "classified"
  | "calendar_checked"
  | "meeting_booked"
  | "crm_updated"
  | "handed_off"
  | "timed_out"
  | "ended"
  | "error";

export interface OfferedSlot {
  label: string;
  start: string;
  minutes: number;
  text: string;
}

export interface ThreadEvent {
  id: string;
  seq: number;
  kind: ThreadEventKind;
  summary: string;
  details: Record<string, unknown>;
  actor: string;
  created_at: string;
}

export interface Conversation {
  id: string;
  draft_id: string;
  company_id: string;
  company_name: string;
  pipeline_stage: PipelineStage | null;
  prospect_name: string;
  prospect_email: string;
  sequence: 1 | 2;
  stage: ThreadStage;
  slot_rounds: number;
  waiting_until: string | null;
  meeting_id: string | null;
  meeting_start: string | null;
  outcome_note: string | null;
  /** The Zoho CRM copy of the stage; null when Zoho is not connected. */
  zoho_status: "synced" | "pending" | "failed" | null;
  zoho_error: string | null;
  is_test: boolean;
  last_event: string | null;
  created_at: string;
  updated_at: string;
}

/** The agent's state object: one place every step reads before acting and writes back after. */
export interface AgentState {
  reply_status:
    | "no_reply"
    | "interested"
    | "not_interested"
    | "counter_proposed"
    | "needs_info"
    | "mixed"
    | "unclear";
  calendar_checked: boolean;
  times_proposed: OfferedSlot[];
  reply_round: number;
  meeting_status: "unscheduled" | "pending_confirmation" | "confirmed";
  crm_logged: boolean;
  requested_time: string | null;
  times_rejected: string[];
  pending: { tool: string } | null;
  failures: Record<string, number>;
  calendar_event?: string | null;
  join_link?: string | null;
  reschedule_link?: string | null;
}

export interface AgentTool {
  name: string;
  description: string;
  retry: { retries: number; on_transient: string; on_permanent: string; why: string } | null;
}

export interface ConversationDetail extends Conversation {
  subject: string;
  reply_to: string | null;
  offered_slots: OfferedSlot[];
  state: AgentState;
  tools: AgentTool[];
  events: ThreadEvent[];
}

export interface AgentConfig {
  replies_configured: boolean;
  reply_domain: string | null;
  setup: string | null;
  ai_configured: boolean;
  poll_seconds: number;
  reply_window_hours: number;
  slot_window_hours: number;
  max_slot_rounds: number;
  calendar: {
    timezone: string;
    hours: string;
    workdays: string;
    meeting_minutes: number;
    source: "google" | "app";
  };
  crm: "zoho" | "app";
}

export interface Conversations {
  items: Conversation[];
  counts: Partial<Record<ThreadStage, number>>;
  config: AgentConfig;
}

export interface AgentCheckResult {
  emails_seen: number;
  replies_processed: number;
  unmatched: number;
  timed_out: number;
  errors: string[];
  threads: Conversations;
}

export interface AgentCalendar {
  timezone: string;
  working_hours: string;
  workdays: string;
  meeting_minutes: number;
  next_free: OfferedSlot[];
}

// ---- The automatic run (Home page)
export type RunStep = "find" | "research" | "fit" | "contacts" | "drafts" | "review";

export interface RunTop {
  company_id: string;
  name: string;
  domain: string;
  score: number | null;
  why: string | null;
  contact_name: string | null;
  contact_title: string | null;
  email: string | null;
  draft_id: string | null;
  draft_status: OutreachStatus | null;
  version: number;
  subject: string | null;
  body: string | null;
  previews: number;
  /** Out of 10, higher the more it was changed; null until it is changed. */
  disagreement: number | null;
  times_changed: number;
  /** What was asked and changed, newest first. */
  history: { kind: "asked" | "rewritten" | "edited"; text: string | null; at: string }[];
  /** Where each fact in the email comes from, in the website's own words. */
  proof: { phrase: string; about: "email" | "person"; quote: string; url: string }[];
  /** Written with the style the agent learned. */
  in_my_style: boolean;
  /** Untouched, and older than the learned style. */
  can_restyle: boolean;
  last_feedback: {
    action: "approve" | "change" | "unclear";
    message: string;
    result: string;
    channel: "email" | "website";
    at: string;
  } | null;
}

/** How the Growth Lead writes, learned from their changes. */
export interface WritingStyle {
  rules: string[];
  learned_from: number;
  updated_at: string;
}

export interface PipelineRun {
  id: string;
  status: "running" | "ready" | "failed";
  step: RunStep;
  error: string | null;
  notes: string[];
  started_at: string;
  completed_at: string | null;
  target: number;
  found: number;
  read: number;
  checked: number;
  style: WritingStyle | null;
  all_sent: boolean;
  /** False until the inbox standing in for the companies is set: approved emails wait. */
  company_email_set: boolean;
  companies: {
    company_id: string;
    name: string;
    domain: string;
    score: number | null;
    status: QualificationStatus | null;
    read: boolean;
  }[];
  top: RunTop[];
  /** Top companies of earlier searches, newest search first. */
  earlier: RunTop[];
}
