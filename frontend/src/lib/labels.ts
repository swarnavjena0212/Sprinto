import type {
  FundingStage,
  IntentLevel,
  QualificationStatus,
  RecommendedAction,
  ResearchStatus,
} from "./types";

export type Tone = "positive" | "warning" | "negative" | "neutral" | "info";

export const QUALIFICATION_META: Record<QualificationStatus, { label: string; tone: Tone }> = {
  qualified: { label: "Qualified", tone: "positive" },
  needs_review: { label: "Needs Review", tone: "warning" },
  research_incomplete: { label: "Research Incomplete", tone: "neutral" },
  not_qualified: { label: "Not Qualified", tone: "negative" },
};

export const INTENT_META: Record<IntentLevel, { label: string; tone: Tone }> = {
  high: { label: "High", tone: "positive" },
  medium: { label: "Medium", tone: "info" },
  low: { label: "Low", tone: "neutral" },
  unknown: { label: "Unknown", tone: "neutral" },
};

export const RESEARCH_META: Record<ResearchStatus, { label: string; tone: Tone }> = {
  complete: { label: "Complete", tone: "positive" },
  in_progress: { label: "In progress", tone: "info" },
  needs_evidence: { label: "Needs evidence", tone: "warning" },
  not_started: { label: "Not started", tone: "neutral" },
};

export const ACTION_META: Record<RecommendedAction, { label: string; tone: Tone }> = {
  contact: { label: "Contact", tone: "positive" },
  research_further: { label: "Research further", tone: "info" },
  human_review: { label: "Needs human review", tone: "warning" },
  reject: { label: "Reject", tone: "negative" },
};

/** Ordinal ranks used for sorting. Higher = stronger. */
export const INTENT_RANK: Record<IntentLevel, number> = {
  high: 3,
  medium: 2,
  low: 1,
  unknown: 0,
};

export const FUNDING_RANK: Record<FundingStage, number> = {
  Unknown: 0,
  Seed: 1,
  "Series A": 2,
  "Series B": 3,
  "Series C": 4,
  "Series D+": 5,
};

const dateFormatter = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "Asia/Kolkata",
});

const dateTimeFormatter = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "Asia/Kolkata",
});

/** Fixed locale + timezone so server and client render identical strings. */
export function formatDate(iso: string): string {
  return dateFormatter.format(new Date(iso));
}

export function formatDateTime(iso: string): string {
  return `${dateTimeFormatter.format(new Date(iso))} IST`;
}
