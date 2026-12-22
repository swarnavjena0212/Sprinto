/**
 * Single access point for data used by the UI.
 *
 * Today every function reads local SAMPLE data. When the FastAPI backend is
 * ready, these become `fetch` calls to the REST API (docs/PROJECT_ARCHITECTURE.md §7)
 * and components do not need to change their props.
 */

import { SAMPLE_ACTIVITY, SAMPLE_COMPANIES, WORKFLOW_STAGES } from "./sample-data";
import type { ActivityEvent, Company, WorkflowStage } from "./types";

/** True while the UI is backed by sample data instead of the backend. */
export const DEMO_MODE = true;

export function getCompanies(): Company[] {
  return SAMPLE_COMPANIES;
}

export function getCompany(id: string): Company | undefined {
  return SAMPLE_COMPANIES.find((c) => c.id === id);
}

export function getActivity(): ActivityEvent[] {
  return [...SAMPLE_ACTIVITY].sort((a, b) => b.timestamp.localeCompare(a.timestamp));
}

export function getWorkflowStages(): WorkflowStage[] {
  return WORKFLOW_STAGES;
}

export interface OverviewMetrics {
  discovered: number;
  qualified: number;
  highIntent: number;
  contacts: number;
  draftsAwaitingApproval: number;
}

export interface SourceSlice {
  source: string;
  count: number;
}

/** How companies entered the workspace (RSS feeds vs the manual Monday list). */
export function getSourceBreakdown(): SourceSlice[] {
  const counts = new Map<string, number>();
  for (const c of getCompanies())
    counts.set(c.discoveredVia, (counts.get(c.discoveredVia) ?? 0) + 1);
  return [...counts.entries()]
    .map(([source, count]) => ({ source, count }))
    .sort((a, b) => b.count - a.count);
}

export interface NextAction {
  companyId: string;
  companyName: string;
  task: string;
  detail: string;
  urgency: "High" | "Medium" | "Low";
}

/** Suggested next steps for the Growth Lead, derived from each company's state. */
export function getNextActions(): NextAction[] {
  const urgency = (c: Company): NextAction["urgency"] =>
    c.intent === "high" ? "High" : c.intent === "medium" ? "Medium" : "Low";

  return getCompanies()
    .filter((c) => c.recommendedAction !== "reject")
    .map((c): NextAction => {
      const base = {
        companyId: c.id,
        companyName: c.name,
        urgency: urgency(c),
      };
      if (c.hasDraftAwaitingApproval)
        return {
          ...base,
          task: `Review draft for ${c.name}`,
          detail: `To ${c.contact?.title ?? "contact"}`,
        };
      if (c.recommendedAction === "human_review")
        return {
          ...base,
          task: `Decide on ${c.name}`,
          detail: "Flagged for human review",
        };
      if (c.recommendedAction === "research_further")
        return {
          ...base,
          task: `Check research on ${c.name}`,
          detail: "More evidence needed",
        };
      return {
        ...base,
        task: `Confirm contact at ${c.name}`,
        detail: c.contact?.email ? c.contact.title : "Email not found yet",
      };
    })
    .sort(
      (a, b) =>
        ["High", "Medium", "Low"].indexOf(a.urgency) - ["High", "Medium", "Low"].indexOf(b.urgency),
    );
}

/** Derived from the company list so the numbers always agree with the table. */
export function getOverviewMetrics(): OverviewMetrics {
  const companies = getCompanies();
  return {
    discovered: companies.length,
    qualified: companies.filter((c) => c.icp.status === "qualified").length,
    highIntent: companies.filter((c) => c.intent === "high").length,
    contacts: companies.filter((c) => c.contact !== null).length,
    draftsAwaitingApproval: companies.filter((c) => c.hasDraftAwaitingApproval).length,
  };
}
