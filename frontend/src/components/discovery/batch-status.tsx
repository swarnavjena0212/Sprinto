"use client";

import { use, useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import {
  ArrowLeft,
  CircleAlert,
  CircleCheck,
  CircleDashed,
  LoaderCircle,
  RotateCw,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { SectionCard } from "@/components/shared/section-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { ErrorState, LoadingState } from "@/components/live/api-states";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import {
  BATCH_META,
  EXECUTION_META,
  FIELD_LABEL,
  LIVE_RESEARCH_META,
  OUTCOME_META,
} from "@/lib/api/labels";
import type {
  BatchResults,
  BatchStatusOut,
  CompanyProgress,
  DiscoverySummary,
} from "@/lib/api/types";
import { usePolling } from "@/lib/api/use-polling";
import { useDataMode } from "@/lib/data-mode";

const ACTIVE_BATCH = new Set(["submitted", "validating", "queued", "processing"]);

export function BatchStatusView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const mode = useDataMode();
  if (mode === "demo") {
    return (
      <p className="rounded-2xl bg-amber-500/[0.08] p-4 text-sm text-amber-900">
        Discovery batches exist only in Live mode. Switch to Live mode in the top bar to view this
        batch.
      </p>
    );
  }
  if (mode === null) return <LoadingState />;
  return <LiveBatch id={id} />;
}

function LiveBatch({ id }: { id: string }) {
  const [retrying, setRetrying] = useState(false);
  const status = usePolling<BatchStatusOut>(
    `batch:${id}`,
    (signal) => api.getBatch(id, signal),
    (b) => ACTIVE_BATCH.has(b.status),
  );
  const batch = status.data;
  const finished = batch ? !ACTIVE_BATCH.has(batch.status) : false;
  // Results (validation outcomes + unavailable fields) are re-read whenever the batch status changes.
  const results = usePolling<BatchResults>(
    `results:${id}:${batch?.status ?? "-"}:${batch?.counts.completed ?? 0}:${batch?.counts.failed ?? 0}`,
    (signal) => api.getBatchResults(id, signal),
    () => false,
  );

  async function retry() {
    setRetrying(true);
    try {
      await api.retryBatch(id);
      toast.success("Retry queued", {
        description: "Failed and partial companies are being researched again.",
      });
      status.refresh();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Retry failed.");
    } finally {
      setRetrying(false);
    }
  }

  if (status.error && !batch) return <ErrorState error={status.error} onRetry={status.refresh} />;
  if (!batch) return <LoadingState label="Loading batch…" />;

  const meta = BATCH_META[batch.status];
  const retryable = batch.counts.failed + batch.counts.partially_completed;

  return (
    <div className="space-y-6">
      <Link
        href="/discovery"
        className="inline-flex items-center gap-1 text-sm font-semibold text-indigo-600 hover:underline"
      >
        <ArrowLeft className="size-4" /> Find companies
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">Discovery batch</h1>
            <StatusBadge label={meta.label} tone={meta.tone} />
          </div>
          <p className="mt-1 text-sm text-slate-600">
            Submitted {new Date(batch.submitted_at).toLocaleString()}
            {batch.file_name ? ` · from ${batch.file_name}` : " · pasted list"}
            {batch.completed_at &&
              ` · finished ${new Date(batch.completed_at).toLocaleTimeString()}`}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {!finished && (
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600">
              <LoaderCircle className="size-3.5 animate-spin text-indigo-500" />
              Checking for updates every 2 seconds
            </span>
          )}
          {finished && retryable > 0 && (
            <Button onClick={retry} disabled={retrying} variant="outline">
              {retrying ? <LoaderCircle className="animate-spin" /> : <RotateCw />}
              Retry {retryable} failed / partial
            </Button>
          )}
        </div>
      </div>

      {status.error && <ErrorState error={status.error} onRetry={status.refresh} />}

      <CountsRow batch={batch} />

      <SectionCard
        title={`Website research (${batch.counts.total})`}
        description="The current stage of each company, as recorded by the backend. Stages: Queued → Fetching website → Extracting information → Saving records → Completed / Partially completed / Failed."
      >
        {batch.companies.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No company in this batch needed research — see the validation results below.
          </p>
        ) : (
          <ul className="divide-y rounded-lg border">
            {batch.companies.map((c) => (
              <CompanyRow
                key={c.execution_id}
                c={c}
                unavailable={
                  results.data?.items.find((i) => i.execution_id === c.execution_id)
                    ?.unavailable_fields ?? []
                }
              />
            ))}
          </ul>
        )}
      </SectionCard>

      <SectionCard
        title={`Validation results (${batch.summary.received})`}
        description="Every submitted entry and what happened to it. Nothing is silently dropped."
      >
        <SummaryChips summary={batch.summary} />
        {results.error && <ErrorState error={results.error} onRetry={results.refresh} />}
        {results.data && (
          <ul className="mt-4 max-h-96 divide-y overflow-y-auto rounded-lg border">
            {results.data.items.map((r) => {
              const m = OUTCOME_META[r.outcome];
              return (
                <li key={r.position} className="flex items-center gap-3 px-3 py-2">
                  <span className="w-14 shrink-0 text-xs text-slate-500 tabular-nums">
                    {r.row_number ? `Row ${r.row_number}` : `#${r.position + 1}`}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-mono text-[13px] text-slate-900">
                      {r.input || <span className="italic text-slate-400">(blank)</span>}
                    </p>
                    <p className="truncate text-xs text-slate-600">
                      {r.domain && r.domain !== r.input ? `→ ${r.domain} · ` : ""}
                      {r.message}
                    </p>
                  </div>
                  <StatusBadge label={m.label} tone={m.tone} />
                </li>
              );
            })}
          </ul>
        )}
      </SectionCard>
    </div>
  );
}

function CountsRow({ batch }: { batch: BatchStatusOut }) {
  const c = batch.counts;
  const cells: [string, number, string][] = [
    ["Waiting", c.queued, "border-slate-200 bg-slate-50 text-slate-800"],
    ["In progress", c.in_progress, "border-indigo-200 bg-indigo-50 text-indigo-800"],
    ["Completed", c.completed, "border-emerald-200 bg-emerald-50 text-emerald-800"],
    ["Partially completed", c.partially_completed, "border-amber-200 bg-amber-50 text-amber-800"],
    ["Failed", c.failed, "border-rose-200 bg-rose-50 text-rose-800"],
  ];
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
      {cells.map(([label, n, cls]) => (
        <div key={label} className={`rounded-xl border p-3 ${cls}`}>
          <p className="text-2xl font-bold tabular-nums">{n}</p>
          <p className="text-xs font-semibold">{label}</p>
        </div>
      ))}
    </div>
  );
}

function CompanyRow({ c, unavailable }: { c: CompanyProgress; unavailable: string[] }) {
  const m = EXECUTION_META[c.status];
  const r = LIVE_RESEARCH_META[c.research_status];
  const Icon = m.active
    ? c.status === "queued"
      ? CircleDashed
      : LoaderCircle
    : c.status === "failed"
      ? CircleAlert
      : CircleCheck;
  const iconCls = m.active
    ? c.status === "queued"
      ? "text-slate-400"
      : "animate-spin text-indigo-500"
    : c.status === "failed"
      ? "text-rose-600"
      : c.status === "partially_completed"
        ? "text-amber-600"
        : "text-emerald-600";
  return (
    <li className="px-3 py-3">
      <div className="flex flex-wrap items-center gap-3">
        <Icon className={`size-4 shrink-0 ${iconCls}`} />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-slate-900">
            {c.name}{" "}
            <span className="font-mono text-xs font-normal text-slate-500">{c.domain}</span>
          </p>
          {c.pages_retrieved !== null && (
            <p className="text-xs text-slate-600">
              {c.pages_retrieved} page{c.pages_retrieved === 1 ? "" : "s"} read
              {c.pages_selected ? ` (homepage + ${c.pages_selected} linked)` : ""}
            </p>
          )}
        </div>
        <StatusBadge label={m.label} tone={m.tone} />
        {!m.active && <StatusBadge label={r.label} tone={r.tone} dot={false} />}
        <Link
          href={`/companies/${c.company_id}`}
          className="text-xs font-semibold text-indigo-600 hover:underline"
        >
          Open record
        </Link>
      </div>
      {(c.error_details || unavailable.length > 0) && (
        <div className="mt-1.5 ml-7 space-y-0.5 text-xs">
          {c.error_details && <p className="text-rose-700">{c.error_details}</p>}
          {unavailable.length > 0 && (
            <p className="text-slate-600">
              Not available: {unavailable.map((f) => FIELD_LABEL[f] ?? f).join(", ")}
            </p>
          )}
        </div>
      )}
    </li>
  );
}

function SummaryChips({ summary }: { summary: DiscoverySummary }) {
  const chips: [string, number, string][] = [
    ["New — queued", summary.created, "bg-emerald-100 text-emerald-800"],
    ["Existing — queued", summary.requeued, "bg-indigo-100 text-indigo-800"],
    ["Already in workspace", summary.already_exists, "bg-slate-100 text-slate-700"],
    ["Duplicate", summary.duplicate_in_batch, "bg-amber-100 text-amber-800"],
    ["Invalid", summary.invalid, "bg-rose-100 text-rose-800"],
    ["Blank", summary.blank, "bg-amber-50 text-amber-800"],
  ];
  return (
    <div className="flex flex-wrap gap-2">
      {chips
        .filter(([, n]) => n > 0)
        .map(([label, n, cls]) => (
          <span key={label} className={`rounded-full px-2.5 py-1 text-xs font-semibold ${cls}`}>
            {n} {label}
          </span>
        ))}
    </div>
  );
}
