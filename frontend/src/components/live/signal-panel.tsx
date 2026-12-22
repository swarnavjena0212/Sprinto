"use client";

import { useState } from "react";
import { Bot, ChevronDown, ExternalLink, Quote, Radio } from "lucide-react";
import { SectionCard } from "@/components/shared/section-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { api } from "@/lib/api/endpoints";
import {
  COMPLIANCE_STAGE_LABEL,
  CONFIDENCE_META,
  EXECUTION_META,
  FRESHNESS_META,
  SIGNAL_CATEGORY_META,
  SIGNAL_STATUS_META,
  SOURCE_STATUS_META,
} from "@/lib/api/labels";
import type { ApiSignal, SignalCategory, SignalRun } from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import { usePolling } from "@/lib/api/use-polling";
import { formatDate, formatDateTime } from "@/lib/labels";
import { cn } from "@/lib/utils";
import { AgentRunControls } from "./agent-run";
import { EmptyState, ErrorState, LoadingState } from "./api-states";
import { EvidenceItem } from "./icp-panel";
import { ReviewForm } from "./review-form";

export const CATEGORIES = Object.keys(SIGNAL_CATEGORY_META).filter(
  (c) => c !== "other",
) as SignalCategory[];

export function SignalPanel({
  companyId,
  assessed,
  onChanged,
}: {
  companyId: string;
  assessed: boolean;
  onChanged: () => void;
}) {
  const [nonce, setNonce] = useState(0);
  const [category, setCategory] = useState<SignalCategory | undefined>();
  const [showRejected, setShowRejected] = useState(false);
  const run = usePolling(
    `sigrun:${companyId}:${nonce}`,
    (s) => api.getSignalRun(companyId, s),
    (r) => Boolean(r && EXECUTION_META[r.status].active),
  );
  const runKey = `${run.data?.id ?? "none"}:${run.data?.status ?? ""}`;
  const signals = useApi(
    `signals:${companyId}:${runKey}:${category ?? "all"}:${showRejected}:${nonce}`,
    (s) => api.getSignals(companyId, { category, includeRejected: showRejected }, s),
  );
  const refresh = () => {
    setNonce((n) => n + 1);
    onChanged();
  };
  const analysed = Boolean(
    run.data && ["completed", "partially_completed"].includes(run.data.status),
  );

  return (
    <SectionCard
      className="min-w-0"
      title={
        <span className="flex items-center gap-2">
          <Radio className="size-4 text-indigo-600" /> Buying signals
        </span>
      }
    >
      <div className="space-y-4">
        <AgentRunControls
          run={run.data}
          hasResult={analysed}
          startLabel="Run buying-signal analysis"
          restartLabel="Refresh signals"
          blockedReason={
            assessed ? null : "Check the fit first. Signals come after it."
          }
          onStart={async (again) => {
            await api.analyzeSignals(companyId, again);
            setNonce((n) => n + 1);
          }}
        />
        {run.error && <ErrorState error={run.error} onRetry={run.refresh} />}
        {run.data && <RunSummary run={run.data} />}

        <div className="flex flex-wrap items-center gap-1.5">
          <FilterChip active={!category} onClick={() => setCategory(undefined)}>
            All
          </FilterChip>
          {CATEGORIES.map((c) => (
            <FilterChip key={c} active={category === c} onClick={() => setCategory(c)}>
              {SIGNAL_CATEGORY_META[c].label}
            </FilterChip>
          ))}
          <label className="ml-auto flex items-center gap-1.5 text-xs font-medium text-slate-600">
            <input
              type="checkbox"
              checked={showRejected}
              onChange={(e) => setShowRejected(e.target.checked)}
            />
            Show rejected
          </label>
        </div>

        {signals.status === "loading" && <LoadingState />}
        {signals.status === "error" && (
          <ErrorState error={signals.error} onRetry={signals.reload} />
        )}
        {signals.status === "success" &&
          (signals.data.length === 0 ? (
            <EmptyState title={analysed ? "No signals found" : "Not analysed yet"}>
              {analysed
                ? "No candidate signals in the sources that could be read. That is not evidence of no buying intent."
                : "Run the analysis to research public sources."}
            </EmptyState>
          ) : (
            <ol className="relative space-y-3 border-l-2 border-indigo-100 pl-4">
              {signals.data.map((s) => (
                <li key={s.id} className="relative">
                  <span className="absolute top-4 -left-[23px] size-3 rounded-full border-2 border-white bg-indigo-500" />
                  <SignalCard signal={s} companyId={companyId} onReviewed={refresh} />
                </li>
              ))}
            </ol>
          ))}
      </div>
    </SectionCard>
  );
}

function RunSummary({ run }: { run: SignalRun }) {
  if (!run.sources.length) return null;
  return (
    <details className="rounded-2xl bg-slate-50 p-3 text-xs text-slate-700">
      <summary className="cursor-pointer font-bold text-slate-800">
        Sources checked ({run.sources.filter((s) => s.status === "retrieved").length} of{" "}
        {run.sources.length} readable)
        {run.details.candidates !== undefined && ` · ${run.details.candidates} candidates`}
        {run.details.duplicate_items_dropped
          ? ` · ${run.details.duplicate_items_dropped} duplicates dropped`
          : ""}
      </summary>
      {run.details.summary && <p className="mt-2 text-slate-700">{run.details.summary}</p>}
      <ul className="mt-2 space-y-1">
        {run.sources.map((s) => (
          <li key={s.source_name} className="flex flex-wrap items-center gap-2">
            <span className="w-32 font-mono font-semibold">{s.source_name}</span>
            <StatusBadge
              label={SOURCE_STATUS_META[s.status].label}
              tone={SOURCE_STATUS_META[s.status].tone}
            />
            {s.items_found > 0 && <span>{s.items_found} items</span>}
            {s.failure_reason && <span className="text-slate-500">{s.failure_reason}</span>}
          </li>
        ))}
      </ul>
      <p className="mt-2 text-slate-500">
        Unreadable sources are recorded, never bypassed. A missing signal is not evidence of no
        intent.
      </p>
    </details>
  );
}

function SignalCard({
  signal: s,
  companyId,
  onReviewed,
}: {
  signal: ApiSignal;
  companyId: string;
  onReviewed: () => void;
}) {
  const [open, setOpen] = useState(false);
  const detail = useApi(open ? `signal:${s.id}:${s.review?.id ?? ""}` : null, (sig) =>
    api.getSignal(companyId, s.id, sig),
  );
  const cat = SIGNAL_CATEGORY_META[s.category];
  const reviewed = s.review && s.effective_status !== s.status;

  return (
    <div
      className={cn(
        "rounded-2xl bg-slate-50 p-3",
        s.effective_status === "rejected_candidate" && "opacity-60",
      )}
    >
      <div className="flex flex-wrap items-center gap-1.5">
        <span className={cn("rounded-md px-2 py-0.5 text-[11px] font-bold", cat.color)}>
          {cat.label}
        </span>
        <StatusBadge
          label={SIGNAL_STATUS_META[s.status].label}
          tone={SIGNAL_STATUS_META[s.status].tone}
        />
        {reviewed && (
          <StatusBadge
            label={`Reviewer: ${SIGNAL_STATUS_META[s.effective_status].label}`}
            tone={SIGNAL_STATUS_META[s.effective_status].tone}
          />
        )}
        <StatusBadge
          label={FRESHNESS_META[s.freshness].label}
          tone={FRESHNESS_META[s.freshness].tone}
          dot={false}
        />
      </div>
      <p className="mt-2 text-sm font-semibold text-slate-900">{s.description}</p>
      {s.compliance_stage && (
        <p className="mt-0.5 text-xs font-semibold text-emerald-800">
          {COMPLIANCE_STAGE_LABEL[s.compliance_stage]}
        </p>
      )}
      <div className="mt-2 grid gap-2 text-xs sm:grid-cols-4">
        <Fact label="Signal strength">
          {s.signal_score !== null ? (
            <span>
              <b className="text-base text-slate-900 tabular-nums">{s.signal_score}</b>/100 ·{" "}
              {s.strength}
            </span>
          ) : (
            "Not scored"
          )}
        </Fact>
        <Fact label="Confidence">
          {s.confidence ? CONFIDENCE_META[s.confidence].label.replace(" confidence", "") : "—"}
        </Fact>
        <Fact label="Published">
          {s.published_at ? formatDate(s.published_at) : "Unknown"}
          {s.published_date_source && (
            <span className="block text-[10px] text-slate-500">{s.published_date_source}</span>
          )}
        </Fact>
        <Fact label="Source">
          {s.source_url ? (
            <a
              href={s.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 font-semibold text-indigo-600 hover:underline"
            >
              {s.source_name} <ExternalLink className="size-3" />
            </a>
          ) : (
            s.source_name
          )}
        </Fact>
      </div>
      <button
        onClick={() => setOpen(!open)}
        className="mt-2 inline-flex items-center gap-1 text-xs font-bold text-indigo-700"
      >
        <ChevronDown className={cn("size-3.5 transition", open && "rotate-180")} />
        {open ? "Hide" : "Inspect evidence, AI interpretation and review"}
      </button>

      {open && (
        <div className="mt-3 space-y-3">
          <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 p-2">
            <p className="flex items-center gap-1 text-[11px] font-bold tracking-wide text-emerald-800 uppercase">
              <Quote className="size-3" /> Direct observation — original source text
            </p>
            {detail.status === "loading" && <LoadingState label="Loading evidence…" />}
            {detail.status === "error" && (
              <ErrorState error={detail.error} onRetry={detail.reload} />
            )}
            {detail.status === "success" && (
              <ul className="mt-1 space-y-2">
                {detail.data.evidence.map((e) => (
                  <li key={e.id}>
                    <EvidenceItem e={e} />
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="rounded-lg border border-amber-200 bg-amber-50/50 p-2 text-sm text-slate-800">
            <p className="flex items-center gap-1 text-[11px] font-bold tracking-wide text-amber-800 uppercase">
              <Bot className="size-3" /> AI interpretation ({s.model_name}) ·{" "}
              {s.observation_type === "inference" ? "inference" : "reads the text directly"}
            </p>
            {s.relevance_explanation && <p className="mt-1">{s.relevance_explanation}</p>}
            {s.uncertainty && (
              <p className="mt-1 text-xs text-slate-700">
                <b>Uncertainty:</b> {s.uncertainty}
              </p>
            )}
            {s.contradictions.length > 0 && (
              <ul className="mt-1 list-disc pl-5 text-xs text-rose-800">
                {s.contradictions.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
            )}
          </div>
          {s.score_components.components && (
            <p className="text-[11px] text-slate-600">
              Score components (scoring {s.scoring_version}):{" "}
              {Object.entries(s.score_components.components)
                .map(([k, v]) => `${k.replaceAll("_", " ")} ${v}`)
                .join(" · ")}
              . {s.score_components.note}
            </p>
          )}
          {detail.status === "success" && detail.data.reviews.length > 0 && (
            <ol className="space-y-1">
              {detail.data.reviews.map((r) => (
                <li key={r.id} className="rounded-lg bg-slate-50 px-3 py-1.5 text-xs">
                  <b>{r.decision_type.replaceAll("_", " ")}</b> by {r.reviewer} ·{" "}
                  {formatDateTime(r.decided_at)}
                  {r.comments && <span className="text-slate-600"> — “{r.comments}”</span>}
                </li>
              ))}
            </ol>
          )}
          <ReviewForm
            companyId={companyId}
            onRecorded={onReviewed}
            note="Your review is added to the audit trail; the AI classification is kept as produced."
            actions={[
              {
                label: "Confirm signal",
                variant: "default",
                build: () => ({ decision_type: "confirm_signal", signal_id: s.id }),
              },
              {
                label: "Reject candidate",
                build: () => ({ decision_type: "reject_signal", signal_id: s.id }),
              },
              {
                label: "Mark for review",
                build: () => ({ decision_type: "mark_signal_for_review", signal_id: s.id }),
              },
            ]}
          />
        </div>
      )}
    </div>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="text-[10px] font-bold tracking-wide text-slate-500 uppercase">{label}</p>
      <div className="text-slate-800">{children}</div>
    </div>
  );
}

export function FilterChip({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      className={cn(
        "rounded-full px-2.5 py-1 text-xs font-semibold ring-1 transition",
        active
          ? "bg-indigo-600 text-white ring-indigo-600"
          : "bg-white text-slate-700 ring-slate-200 hover:bg-slate-50",
      )}
    >
      {children}
    </button>
  );
}
