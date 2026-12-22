import { INTENT_RANK } from "./labels";
import type { Company } from "./types";

/**
 * Ranks companies for the "Priority companies" table (default sort).
 * Higher score = should be looked at sooner.
 *
 * This answers the Growth Lead's first question: "Which companies should I
 * prioritise?" It is a UI ordering only — it never changes a company's
 * qualification status.
 */
export function priorityScore(company: Company): number {
  // TODO(human): Decide how the Growth Lead's priority list is ordered.
  // The placeholder below ranks by ICP status first, then intent, then score.
  // Replace it with your own rule (see the Learn by Doing note in chat).
  const statusWeight: Record<Company["icp"]["status"], number> = {
    qualified: 300,
    needs_review: 200,
    research_incomplete: 100,
    not_qualified: 0,
  };

  return (
    statusWeight[company.icp.status] +
    INTENT_RANK[company.intent] * 20 +
    (company.icp.score ?? 0) / 10
  );
}
