/**
 * Domain types shared by the UI.
 *
 * These mirror the entities planned in docs/PROJECT_ARCHITECTURE.md §4 so that
 * the sample data in `sample-data.ts` can later be swapped for backend API
 * responses without changing component props.
 */

export type QualificationStatus =
  "qualified" | "not_qualified" | "needs_review" | "research_incomplete";

export type IntentLevel = "high" | "medium" | "low" | "unknown";

export type ResearchStatus = "complete" | "in_progress" | "needs_evidence" | "not_started";

export type RecommendedAction = "contact" | "research_further" | "reject" | "human_review";

export type FundingStage = "Seed" | "Series A" | "Series B" | "Series C" | "Series D+" | "Unknown";

export type SignalCategory =
  "Compliance readiness" | "Security hiring" | "Enterprise pressure" | "Trust page" | "Funding";

export interface IcpReason {
  /** Rubric criterion, e.g. "Series A–C" (Stage 1) or "Enterprise signals" (Stage 2). */
  criterion: string;
  /** true = met, false = not met, null = not enough evidence yet. */
  met: boolean | null;
  note: string;
}

export interface BuyingSignal {
  category: SignalCategory;
  description: string;
  source: string;
  sourceUrl: string;
}

export interface Evidence {
  id: string;
  sourceUrl: string;
  pageTitle: string;
  excerpt: string;
  /** ISO 8601 */
  collectedAt: string;
  /** Rubric criterion this evidence supports or contradicts. */
  supports: string;
}

/** POC hierarchy from the Components Map: Compliance/Security → CTO → CEO. */
export type PocLevel = "Compliance / Security" | "CTO" | "CEO";

export interface SuggestedContact {
  name: string;
  title: string;
  pocLevel: PocLevel;
  email: string | null;
}

export interface Company {
  id: string;
  name: string;
  domain: string;
  website: string;
  industry: string;
  businessModel: string;
  fundingStage: FundingStage;
  headquarters: string;
  discoveredVia: string;
  /** ISO 8601 */
  discoveredAt: string;
  icp: {
    /** Illustrative 0–100 score; null when not yet assessed. */
    score: number | null;
    status: QualificationStatus;
    reasons: IcpReason[];
  };
  intent: IntentLevel;
  researchStatus: ResearchStatus;
  recommendedAction: RecommendedAction;
  actionRationale: string;
  signals: BuyingSignal[];
  evidence: Evidence[];
  contact: SuggestedContact | null;
  hasDraftAwaitingApproval: boolean;
}

export type ActivityType =
  "discovered" | "icp_assessed" | "signal_found" | "needs_evidence" | "contact_found";

export interface ActivityEvent {
  id: string;
  type: ActivityType;
  title: string;
  description: string;
  companyId: string | null;
  /** ISO 8601 */
  timestamp: string;
}

export interface WorkflowStage {
  id: string;
  name: string;
  description: string;
  /** Development roadmap phase that implements this stage. */
  phase: number;
  /** Where the stage comes from: the Components Map, the case study, or both. */
  source: "Map" | "Case" | "Map + Case";
}
