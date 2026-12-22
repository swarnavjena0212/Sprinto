import { api } from "@/lib/api/endpoints";
import type {
  ApiAssessment,
  ContactsOverview,
  ConversationDetail,
  DraftQueue,
  PipelineRun,
  QualificationQueueItem,
} from "@/lib/api/types";

/** Where the AI was used. The order is the colour order of the charts. */
export const COST_STEPS = [
  { key: "fit", label: "Checking fit", color: "#0a84ff" },
  { key: "people", label: "Finding people", color: "#30a46c" },
  { key: "emails", label: "Writing emails", color: "#bf5af2" },
  { key: "replies", label: "Reading replies", color: "#d9822b" },
] as const;

export type CostStep = (typeof COST_STEPS)[number]["key"];

export interface AiCall {
  id: string;
  step: CostStep;
  at: string;
  usd: number;
  /** True when the backend keeps no token count for this kind of call. */
  estimated: boolean;
}

/** US dollars per 1M tokens, paid tier. Source: ai.google.dev/gemini-api/docs/pricing, 2026-12-23. */
const PRICES: Record<string, { input: number; output: number }> = {
  "gemini-3.1-flash-lite": { input: 0.25, output: 1.5 },
  "gemini-3.5-flash-lite": { input: 0.3, output: 2.5 },
  "gemini-3.8-flash": { input: 0.75, output: 3.75 },
};
const DEFAULT_MODEL = "gemini-3.5-flash-lite";

/** Typical size of calls whose tokens are not saved. Always shown as an estimate. */
const TYPICAL = {
  reply: { prompt_tokens: 3000, output_tokens: 200 },
  rewrite: { prompt_tokens: 1800, output_tokens: 300 },
};

type Usage = { prompt_tokens?: number; output_tokens?: number; total_tokens?: number };

function toCall(
  id: string,
  step: CostStep,
  at: string,
  usage: Usage | undefined,
  model: string | undefined | null,
  estimated = false,
): AiCall | null {
  const input = usage?.prompt_tokens ?? 0;
  // Google bills thinking as output; only the total includes it.
  const output = Math.max(usage?.output_tokens ?? 0, (usage?.total_tokens ?? 0) - input);
  if (input + output === 0) return null;
  const known = model ? PRICES[model] : undefined;
  const price = known ?? PRICES[DEFAULT_MODEL];
  return {
    id,
    step,
    at,
    usd: (input * price.input + output * price.output) / 1_000_000,
    estimated: estimated || !known,
  };
}

/** One saved record to read. `key` changes when there is something new behind it. */
export interface CostJob {
  key: string;
  load: () => Promise<{ calls: (AiCall | null)[]; lookups?: number }>;
}

const fromAssessment = (a: ApiAssessment) =>
  toCall(`fit:${a.id}`, "fit", a.assessed_at, a.llm_metadata.usage, a.llm_metadata.model);

export function costJobs(
  runId: string | undefined,
  fit: QualificationQueueItem[] | undefined,
  contacts: ContactsOverview | undefined,
  drafts: DraftQueue | undefined,
): CostJob[] {
  return [
    ...(fit ?? []).flatMap((q) =>
      q.assessment
        ? [
            {
              key: `fit:${q.assessment.id}`,
              load: async () => {
                const all = await api.listAssessments(q.company_id);
                const byAi = all.filter((a) => a.assessed_by === "ai_agent");
                const full = await Promise.all(
                  byAi.map((a) => api.getAssessmentById(q.company_id, a.id)),
                );
                return { calls: full.map(fromAssessment) };
              },
            },
          ]
        : [],
    ),
    ...(drafts?.items ?? []).map((d) => ({
      key: `draft:${d.id}`,
      load: async () => {
        const draft = await api.getDraft(d.id);
        const { usage } = draft.generation_details as { usage?: Usage };
        const { generated_at, model_name } = draft.original;
        return { calls: [toCall(`draft:${d.id}`, "emails", generated_at, usage, model_name)] };
      },
    })),
    ...(contacts?.companies ?? [])
      .filter((c) => c.contacts > 0)
      .map((c) => ({
        key: `people:${c.company_id}:${runId ?? ""}`,
        load: async () => {
          const run = await api.getContactRun(c.company_id);
          const details = (run?.details ?? {}) as {
            interpretation?: { llm?: { usage?: Usage; model?: string } };
            email?: { lookups?: unknown[] };
          };
          const llm = details.interpretation?.llm;
          return {
            calls: run
              ? [toCall(`people:${run.id}`, "people", run.created_at, llm?.usage, llm?.model)]
              : [],
            lookups: details.email?.lookups?.length ?? 0,
          };
        },
      })),
  ];
}

/** Replies and rewrites: counted exactly, priced at a typical size. */
export function estimatedCalls(
  run: PipelineRun | null | undefined,
  threads: ConversationDetail[],
): AiCall[] {
  const replies = threads.flatMap((t) =>
    t.events
      .filter((e) => e.kind === "classified" && !e.details.resumed)
      .map((e) =>
        toCall(
          `reply:${e.id}`,
          "replies",
          e.created_at,
          TYPICAL.reply,
          typeof e.details.model === "string" ? e.details.model : DEFAULT_MODEL,
          true,
        ),
      ),
  );
  const rewrites = (run?.top ?? []).flatMap((t) =>
    t.history
      .filter((h) => h.kind === "rewritten")
      .map((h) =>
        toCall(
          `rewrite:${t.draft_id}:${h.at}`,
          "emails",
          h.at,
          TYPICAL.rewrite,
          DEFAULT_MODEL,
          true,
        ),
      ),
  );
  return [...replies, ...rewrites].filter((c) => c !== null);
}

export function money(usd: number): string {
  if (usd === 0) return "$0";
  return `$${usd.toFixed(usd < 0.1 ? 4 : usd < 10 ? 3 : 2)}`;
}
