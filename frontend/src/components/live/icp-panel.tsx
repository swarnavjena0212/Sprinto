"use client";

import { plainQuote } from "@/lib/plain";
import { useState } from "react";
import { Bot, ExternalLink, Gauge, History, ShieldAlert, UserCheck } from "lucide-react";
import { SectionCard } from "@/components/shared/section-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { api } from "@/lib/api/endpoints";
import {
  CONFIDENCE_META,
  DIMENSION_LABEL,
  DIMENSION_STATUS_META,
  EXECUTION_META,
  QUALIFICATION_META,
} from "@/lib/api/labels";
import type {
  ApiAssessment,
  ApiEvidence,
  IcpDimensionKey,
  QualificationStatus,
} from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import { usePolling } from "@/lib/api/use-polling";
import { formatDateTime } from "@/lib/labels";
import { cn } from "@/lib/utils";
import { AgentRunControls } from "./agent-run";
import { EmptyState, ErrorState, LoadingState } from "./api-states";
import { ReviewForm } from "./review-form";

const DIMENSIONS: IcpDimensionKey[] = [
  "business_model_fit",
  "company_stage",
  "enterprise_orientation",
  "compliance_relevance",
];

export function IcpPanel({
  companyId,
  researched,
  onChanged,
}: {
  companyId: string;
  researched: boolean;
  onChanged: () => void;
}) {
  const [nonce, setNonce] = useState(0);
  const run = usePolling(
    `qualrun:${companyId}:${nonce}`,
    (s) => api.getQualificationRun(companyId, s),
    (r) => Boolean(r && EXECUTION_META[r.status].active),
  );
  const resultKey = run.data?.result_id ?? run.data?.status ?? "none";
  const assessment = useApi(`assessment:${companyId}:${resultKey}:${nonce}`, (s) =>
    api.getAssessment(companyId, s),
  );
  const history = useApi(`assessments:${companyId}:${resultKey}:${nonce}`, (s) =>
    api.listAssessments(companyId, s),
  );
  const [selected, setSelected] = useState<string | null>(null);
  const older = useApi(selected ? `assessment-by-id:${selected}:${nonce}` : null, (s) =>
    api.getAssessmentById(companyId, selected!, s),
  );

  const refreshAll = () => {
    setNonce((n) => n + 1);
    onChanged();
  };
  const latest = assessment.status === "success" ? assessment.data : null;
  const shown = selected && older.status === "success" ? older.data : latest;

  return (
    <SectionCard
      className="min-w-0"
      title={
        <span className="flex items-center gap-2">
          <Gauge className="size-4 text-indigo-600" /> Is it a fit?
        </span>
      }
    >
      <div className="space-y-5">
        <AgentRunControls
          run={run.data}
          hasResult={Boolean(latest)}
          startLabel="Check fit"
          restartLabel="Reassess"
          blockedReason={
            researched ? null : "Run website research first — qualification only uses its evidence."
          }
          onStart={async (again) => {
            await api.qualify(companyId, again);
            setNonce((n) => n + 1);
          }}
        />
        {run.error && <ErrorState error={run.error} onRetry={run.refresh} />}

        {assessment.status === "loading" && <LoadingState />}
        {assessment.status === "error" && (
          <ErrorState error={assessment.error} onRetry={assessment.reload} />
        )}
        {assessment.status === "success" && !latest && (
          <EmptyState title="Not assessed yet">
            Check the fit to see the result.
          </EmptyState>
        )}

        {shown && (
          <>
            {selected && (
              <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-900">
                Viewing an earlier assessment from {formatDateTime(shown.assessed_at)}.{" "}
                <button className="underline" onClick={() => setSelected(null)}>
                  Back to latest
                </button>
              </p>
            )}
            <AssessmentView a={shown} />
            {!selected && <ReviewSection a={shown} companyId={companyId} onRecorded={refreshAll} />}
          </>
        )}

        {history.status === "success" && history.data.length > 1 && (
          <div>
            <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-800">
              <History className="size-4 text-indigo-600" /> Assessment history
            </h3>
            <ol className="mt-2 space-y-1.5">
              {history.data.map((h, i) => (
                <li key={h.id}>
                  <button
                    onClick={() => setSelected(i === 0 ? null : h.id)}
                    className={cn(
                      "flex w-full flex-wrap items-center gap-2 rounded-lg border px-3 py-1.5 text-left text-xs hover:bg-slate-50",
                      (selected ?? history.data[0].id) === h.id &&
                        "border-indigo-300 bg-indigo-50/60",
                    )}
                  >
                    <span className="font-semibold text-slate-800">
                      {formatDateTime(h.assessed_at)}
                    </span>
                    <StatusBadge
                      label={QUALIFICATION_META[h.qualification_status].label}
                      tone={QUALIFICATION_META[h.qualification_status].tone}
                    />
                    <span className="text-slate-600">score {h.icp_score ?? "—"}</span>
                    <span className="text-slate-500">{h.model_name}</span>
                    {i === 0 && <span className="font-semibold text-indigo-700">latest</span>}
                  </button>
                </li>
              ))}
            </ol>
          </div>
        )}
      </div>
    </SectionCard>
  );
}

function AssessmentView({ a }: { a: ApiAssessment }) {
  const status = QUALIFICATION_META[a.qualification_status];
  const evidenceById = new Map(a.evidence.map((e) => [e.id, e]));
  const [focus, setFocus] = useState<string | null>(null);
  const coverage = a.scoring_details.evidence_coverage;

  return (
    <div className="space-y-5">
      {/* Overview: status, score and confidence are separate numbers on purpose. */}
      <div className="grid gap-3 sm:grid-cols-4">
        <Tile label="Status">
          <StatusBadge label={status.label} tone={status.tone} className="text-sm" />
          <p className="mt-1 text-[11px] text-slate-600">{status.hint}</p>
        </Tile>
        <Tile label="ICP score">
          <p className="text-3xl font-bold text-slate-900 tabular-nums">{a.icp_score ?? "—"}</p>
          <p className="text-[11px] text-slate-600">
            {a.icp_score === null
              ? "Not scored: too little evidence"
              : "out of 100 · fit, not intent"}
          </p>
        </Tile>
        <Tile label="Confidence">
          {a.confidence ? (
            <StatusBadge
              label={CONFIDENCE_META[a.confidence].label}
              tone={CONFIDENCE_META[a.confidence].tone}
            />
          ) : (
            "—"
          )}
          {coverage !== undefined && (
            <p className="mt-1 text-[11px] text-slate-600">
              Evidence covers {Math.round(coverage * 100)}% of the weighted dimensions
            </p>
          )}
        </Tile>
        <Tile label="Assessed">
          <p className="text-sm font-semibold text-slate-900">{formatDateTime(a.assessed_at)}</p>
          <p className="mt-1 flex items-center gap-1 text-[11px] text-slate-600">
            <Bot className="size-3" /> {a.model_name ?? "unknown model"}
          </p>
        </Tile>
      </div>
      <p className="text-[11px] font-medium text-slate-500">
        AI assessment by {a.model_name} · prompt {a.prompt_version} · scoring {a.rubric_version}
        {a.llm_metadata.latency_ms !== undefined && ` · ${a.llm_metadata.latency_ms} ms`}
        {a.model_recommendation && a.model_recommendation !== a.qualification_status && (
          <>
            {" "}
            · the model itself recommended{" "}
            <b>{QUALIFICATION_META[a.model_recommendation].label.toLowerCase()}</b>; the scoring
            rules decided the status
          </>
        )}
      </p>

      <div>
        <h3 className="text-sm font-bold text-slate-800">Why</h3>
        <p className="mt-1 text-sm text-slate-700">{a.explanation}</p>
        {a.supporting_reasons.length > 0 && (
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-700">
            {a.supporting_reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        )}
        {a.recommended_action && (
          <p className="mt-2 rounded-lg bg-indigo-50 px-3 py-2 text-sm text-indigo-900">
            <b>Suggested next step:</b> {a.recommended_action}
          </p>
        )}
      </div>

      <div>
        <h3 className="text-sm font-bold text-slate-800">Dimensions</h3>
        <div className="mt-2 grid gap-3 md:grid-cols-2">
          {DIMENSIONS.map((key) => {
            const d = a.dimensions[key];
            if (!d) return null;
            const meta = DIMENSION_STATUS_META[d.status];
            const weight = a.scoring_details.weights?.[key];
            return (
              <div key={key} className="rounded-2xl bg-slate-50 p-3">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-bold text-slate-900">{DIMENSION_LABEL[key]}</p>
                  <StatusBadge label={meta.label} tone={meta.tone} />
                </div>
                <div className="mt-2 h-1.5 rounded-full bg-slate-100">
                  <div className={cn("h-1.5 rounded-full", meta.bar, meta.width)} />
                </div>
                <p className="mt-1 text-[11px] text-slate-500">
                  Weight {weight !== undefined ? `${Math.round(weight * 100)}%` : "—"}
                  {d.status === "unknown" && " · excluded from the score (unknown is not negative)"}
                </p>
                <p className="mt-2 text-sm text-slate-700">{d.reasoning}</p>
                {d.observed_facts.length > 0 && (
                  <ul className="mt-2 space-y-0.5 text-xs text-slate-700">
                    {d.observed_facts.map((f) => (
                      <li key={f}>
                        <span className="font-bold text-emerald-700">Fact</span> {f}
                      </li>
                    ))}
                  </ul>
                )}
                {d.inferences.length > 0 && (
                  <ul className="mt-1 space-y-0.5 text-xs text-slate-700">
                    {d.inferences.map((f) => (
                      <li key={f}>
                        <span className="font-bold text-amber-700">AI inference</span> {f}
                      </li>
                    ))}
                  </ul>
                )}
                {d.validation_note && (
                  <p className="mt-2 flex gap-1 text-xs text-amber-800">
                    <ShieldAlert className="size-3.5 shrink-0" /> {d.validation_note}
                  </p>
                )}
                {d.evidence_ids.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {d.evidence_ids.map((id, i) => (
                      <button
                        key={id}
                        onClick={() => setFocus(focus === id ? null : id)}
                        className={cn(
                          "rounded-md px-1.5 py-0.5 text-[11px] font-semibold ring-1",
                          focus === id
                            ? "bg-indigo-600 text-white ring-indigo-600"
                            : "bg-indigo-50 text-indigo-700 ring-indigo-200",
                        )}
                      >
                        Evidence {i + 1}
                      </button>
                    ))}
                  </div>
                )}
                {focus && d.evidence_ids.includes(focus) && evidenceById.get(focus) && (
                  <EvidenceItem e={evidenceById.get(focus)!} className="mt-2" />
                )}
              </div>
            );
          })}
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <ListBlock title="Missing information" items={a.missing_information} empty="None listed." />
        <ListBlock title="Contradictions" items={a.contradictions} empty="None found." />
      </div>

      {a.validation_issues.length > 0 && (
        <div className="rounded-2xl bg-amber-500/[0.08] p-3">
          <p className="text-xs font-bold text-amber-900">
            Evidence references rejected by validation ({a.validation_issues.length})
          </p>
          <ul className="mt-1 space-y-0.5 text-xs text-amber-900">
            {a.validation_issues.map((v, i) => (
              <li key={i}>
                {v.dimension ? `${DIMENSION_LABEL[v.dimension as IcpDimensionKey]}: ` : ""}
                {v.reason}
                {v.evidence_id && (
                  <span className="font-mono"> ({v.evidence_id.slice(0, 8)}…)</span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {a.scoring_details.rules_applied && (
        <details className="rounded-2xl bg-slate-50 p-3 text-xs text-slate-700">
          <summary className="cursor-pointer font-bold text-slate-800">
            How the score was calculated
          </summary>
          <p className="mt-2">
            Each known dimension earns points (strong 100, moderate 65, weak 30, not a fit 0),
            weighted and averaged. Unknown dimensions are left out rather than counted as zero. Raw
            score: {a.scoring_details.raw_score ?? "—"}.
          </p>
          <ul className="mt-1 list-disc pl-5">
            {a.scoring_details.rules_applied.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </details>
      )}

      <div>
        <h3 className="text-sm font-bold text-slate-800">
          Supporting evidence ({a.evidence.length})
        </h3>
        {a.evidence.length === 0 ? (
          <p className="mt-1 text-sm text-slate-600">No evidence passed validation.</p>
        ) : (
          <ul className="mt-2 max-h-96 space-y-2 overflow-y-auto pr-1">
            {a.evidence.map((e) => (
              <li key={e.id}>
                <EvidenceItem e={e} />
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function ReviewSection({
  a,
  companyId,
  onRecorded,
}: {
  a: ApiAssessment;
  companyId: string;
  onRecorded: () => void;
}) {
  const [override, setOverride] = useState<QualificationStatus>("not_qualified");
  return (
    <div className="space-y-3">
      <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-800">
        <UserCheck className="size-4 text-indigo-600" /> Your decision
      </h3>
      {a.reviews.length > 0 && (
        <ol className="space-y-1.5">
          {a.reviews.map((r) => (
            <li key={r.id} className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-700">
              <b>{r.decision_type.replaceAll("_", " ")}</b>
              {r.qualification_status &&
                ` → ${QUALIFICATION_META[r.qualification_status].label}`}{" "}
              by {r.reviewer} · {formatDateTime(r.decided_at)}
              {r.comments && <p className="text-slate-600">“{r.comments}”</p>}
            </li>
          ))}
        </ol>
      )}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <label htmlFor={`override-${a.id}`} className="font-semibold text-slate-700">
          If rejecting, your status:
        </label>
        <select
          id={`override-${a.id}`}
          value={override}
          onChange={(e) => setOverride(e.target.value as QualificationStatus)}
          className="rounded-md border bg-white px-2 py-1"
        >
          {(Object.keys(QUALIFICATION_META) as QualificationStatus[])
            .filter((s) => s !== a.qualification_status)
            .map((s) => (
              <option key={s} value={s}>
                {QUALIFICATION_META[s].label}
              </option>
            ))}
        </select>
      </div>
      <ReviewForm
        companyId={companyId}
        onRecorded={onRecorded}
        note="Your decision is added to the audit trail. The AI assessment above is kept exactly as produced."
        actions={[
          {
            label: "Accept recommendation",
            variant: "default",
            build: () => ({ decision_type: "accept_recommendation", assessment_id: a.id }),
          },
          {
            label: "Reject recommendation",
            build: (c) =>
              c
                ? {
                    decision_type: "qualification_override",
                    assessment_id: a.id,
                    qualification_status:
                      override === a.qualification_status ? "needs_review" : override,
                  }
                : "Add a comment explaining why you are rejecting the recommendation.",
          },
          {
            label: "Mark for manual review",
            build: () => ({ decision_type: "mark_for_review", assessment_id: a.id }),
          },
        ]}
      />
    </div>
  );
}

export function EvidenceItem({ e, className }: { e: ApiEvidence; className?: string }) {
  return (
    <div className={cn("rounded-lg border bg-white px-3 py-2 text-sm", className)}>
      <div className="flex flex-wrap items-center gap-1.5">
        <StatusBadge
          label={e.kind === "observed_fact" ? "Direct quote from source" : "Inference"}
          tone={e.kind === "observed_fact" ? "positive" : "warning"}
        />
        <span className="text-[11px] font-bold text-slate-500 uppercase">
          {e.category.replaceAll("_", " ")}
        </span>
        {e.source_name && <span className="text-[11px] text-slate-500">· {e.source_name}</span>}
      </div>
      <p className="mt-1 text-slate-800">“{plainQuote(e.excerpt)}”</p>
      <a
        href={e.source_url}
        target="_blank"
        rel="noopener noreferrer"
        className="mt-1 flex items-center gap-1 truncate text-xs font-medium text-indigo-600 hover:underline"
      >
        {e.page_title ?? e.source_url} <ExternalLink className="size-3 shrink-0" />
      </a>
      <p className="text-[11px] text-slate-500">
        {e.published_at !== undefined &&
          (e.published_at
            ? `Published ${formatDateTime(e.published_at)} · `
            : "Publication date unknown · ")}
        Retrieved {formatDateTime(e.collected_at)}
      </p>
    </div>
  );
}

function Tile({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="rounded-2xl bg-slate-50 p-3">
      <p className="text-[11px] font-bold tracking-wide text-slate-500 uppercase">{label}</p>
      <div className="mt-1">{children}</div>
    </div>
  );
}

function ListBlock({ title, items, empty }: { title: string; items: string[]; empty: string }) {
  return (
    <div className="rounded-2xl bg-slate-50 p-3">
      <h3 className="text-sm font-bold text-slate-800">{title}</h3>
      {items.length === 0 ? (
        <p className="mt-1 text-xs text-slate-500">{empty}</p>
      ) : (
        <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm text-slate-700">
          {items.map((i) => (
            <li key={i}>{i}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
