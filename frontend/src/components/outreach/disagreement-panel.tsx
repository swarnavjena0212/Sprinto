"use client";

import { Check, Info, Minus } from "lucide-react";
import { StatusBadge } from "@/components/shared/status-badge";
import { DISAGREEMENT_LEVEL_META } from "@/lib/api/labels";
import type { DisagreementScore, ScoreParameter } from "@/lib/api/types";
import { formatDateTime } from "@/lib/labels";
import { cn } from "@/lib/utils";

const BAR: Record<ScoreParameter["key"], string> = {
  magnitude: "bg-indigo-600",
  change_count: "bg-sky-500",
  semantic: "bg-violet-500",
  structural: "bg-amber-500",
  subject: "bg-emerald-500",
};

/** The distinction the dashboard must make clear: intervention, not AI quality. */
export function InterventionNote({ className }: { className?: string }) {
  return (
    <p
      className={cn(
        "flex items-start gap-2 rounded-2xl bg-indigo-600/[0.06] px-4 py-3 text-[13px] leading-relaxed text-slate-700",
        className,
      )}
    >
      <Info className="mt-0.5 size-4 shrink-0 text-indigo-600" />
      <span>
        <b className="font-semibold text-slate-900">High score ≠ bad AI.</b> It shows how much you changed the draft.
      </span>
    </p>
  );
}

function ParameterDetails({ p }: { p: ScoreParameter }) {
  const d = p.details;
  if (p.key === "magnitude")
    return (
      <p>
        {d.label}: {d.words_original} → {d.words_edited} words, {d.words_removed} removed,{" "}
        {d.words_added} added ({Math.round(d.similarity * 100)}% similar).
      </p>
    );
  if (p.key === "change_count")
    return (
      <p>
        {d.total} change{d.total === 1 ? "" : "s"}: {d.body_insertions} insertions,{" "}
        {d.body_deletions} deletions, {d.body_replacements} replacements in the body;{" "}
        {d.subject_changes} in the subject.
      </p>
    );
  if (p.key === "semantic")
    return (
      <div className="space-y-1.5">
        <ul className="grid gap-1 sm:grid-cols-2">
          {(d.checks as { key: string; label: string; fired: boolean }[]).map((c) => (
            <li key={c.key} className="flex items-center gap-1.5">
              {c.fired ? (
                <Check className="size-3.5 text-violet-600" />
              ) : (
                <Minus className="size-3.5 text-slate-300" />
              )}
              <span className={c.fired ? "text-slate-800" : "text-slate-400"}>{c.label}</span>
            </li>
          ))}
        </ul>
        <p>
          Vocabulary shift {Math.round(d.vocabulary_distance * 100)}% · product pitch {d.pitch}
        </p>
      </div>
    );
  if (p.key === "structural")
    return (
      <div className="space-y-1.5">
        <ul className="grid gap-1 sm:grid-cols-2">
          {(d.sections as { key: string; label: string; status: string; change: number }[]).map(
            (s) => (
              <li key={s.key} className="flex justify-between gap-2">
                <span>{s.label}</span>
                <span className="text-slate-500 tabular-nums">
                  {s.status} · {Math.round(s.change * 100)}%
                </span>
              </li>
            ),
          )}
        </ul>
        <p>
          {d.order_changed ? "Section order changed. " : ""}
          {d.sentences_moved} sentence{d.sentences_moved === 1 ? "" : "s"} moved.
        </p>
      </div>
    );
  return d.changes === 0 ? (
    <p>Subject unchanged.</p>
  ) : (
    <p>
      “{d.original}” → “{d.edited}”
    </p>
  );
}

export function DisagreementPanel({ score }: { score: DisagreementScore }) {
  const level = DISAGREEMENT_LEVEL_META[score.level];
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
        <div>
          <p className="text-[13px] font-medium text-slate-500">Disagreement score</p>
          <p className="font-[family-name:var(--font-heading)] text-[56px] leading-none font-semibold tracking-[-0.04em] text-slate-900 tabular-nums">
            {score.score}
            <span className="text-[22px] font-medium tracking-normal text-slate-400">/100</span>
          </p>
        </div>
        <div className="space-y-1 pb-1.5">
          <StatusBadge label={`${level.label} intervention`} tone={level.tone} />
          <p className="max-w-md text-[13px] text-slate-600">{score.breakdown.level.explanation}</p>
        </div>
      </div>

      <InterventionNote />

      <ul className="space-y-3.5">
        {score.breakdown.parameters.map((p) => (
          <li key={p.key}>
            <details className="group">
              <summary className="flex cursor-pointer list-none items-center gap-3 [&::-webkit-details-marker]:hidden">
                <span className="w-40 shrink-0 text-[13.5px] font-medium text-slate-900">
                  {p.label}
                </span>
                <span className="relative h-2 flex-1 overflow-hidden rounded-full bg-black/[0.06]">
                  <span
                    className={cn(
                      "absolute inset-y-0 left-0 rounded-full transition-[width] duration-700 ease-[var(--ease-apple)]",
                      BAR[p.key],
                    )}
                    style={{ width: `${p.value}%` }}
                  />
                </span>
                <span className="w-10 text-right text-[13.5px] font-semibold text-slate-900 tabular-nums">
                  {Math.round(p.value)}
                </span>
                <span className="hidden w-28 text-right text-[12px] text-slate-500 tabular-nums sm:block">
                  × {Math.round(p.normalized_weight * 100)}% = {p.contribution.toFixed(1)}
                </span>
              </summary>
              <div className="mt-2 ml-0 space-y-1.5 rounded-2xl bg-slate-50 px-4 py-3 text-[12.5px] leading-relaxed text-slate-600 sm:ml-[10.75rem]">
                <ParameterDetails p={p} />
                <p className="text-slate-500">
                  <span className="font-medium text-slate-700">How: </span>
                  {p.method}
                </p>
              </div>
            </details>
          </li>
        ))}
      </ul>

      <p className="text-[12px] text-slate-500">
        {score.breakdown.formula} · method{" "}
        <span className="font-medium text-slate-700">{score.methodology_version}</span> · scored{" "}
        {formatDateTime(score.computed_at)}. Stored with its weights, so later changes to the method
        never rewrite this result. Click a row for the calculation.
      </p>
    </div>
  );
}
