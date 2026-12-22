"use client";

import { useState } from "react";
import { ArrowRight, MoveVertical } from "lucide-react";
import { StatusBadge } from "@/components/shared/status-badge";
import type { DiffOp, DraftComparison, SentenceChange } from "@/lib/api/types";
import type { Tone } from "@/lib/labels";
import { cn } from "@/lib/utils";
import { Segmented } from "./segmented";

const DEL = "rounded-[3px] bg-rose-500/[0.14] text-rose-800 line-through decoration-rose-500/60";
const INS = "rounded-[3px] bg-emerald-500/[0.16] text-emerald-900";

/** Inline: one text, removed words struck through, added words highlighted. */
export function Inline({ ops }: { ops: DiffOp[] }) {
  return (
    <>
      {ops.map((o, i) => {
        if (o.op === "equal") return <span key={i}>{o.a}</span>;
        return (
          <span key={i}>
            {o.a && (
              <del className={DEL} aria-label={`removed: ${o.a}`}>
                {o.a}
              </del>
            )}
            {o.b && (
              <ins className={cn(INS, "no-underline")} aria-label={`added: ${o.b}`}>
                {o.b}
              </ins>
            )}
          </span>
        );
      })}
    </>
  );
}

/** One side of the side-by-side view. */
function Side({ ops, side }: { ops: DiffOp[]; side: "a" | "b" }) {
  return (
    <>
      {ops.map((o, i) => {
        const t = o[side];
        if (!t) return null;
        if (o.op === "equal") return <span key={i}>{t}</span>;
        return (
          <span key={i} className={side === "a" ? DEL : INS}>
            {t}
          </span>
        );
      })}
    </>
  );
}

const SENTENCE_META: Record<SentenceChange["kind"], { label: string; tone: Tone }> = {
  unchanged: { label: "Unchanged", tone: "neutral" },
  modified: { label: "Wording changed", tone: "info" },
  rewritten: { label: "Rewritten", tone: "warning" },
  added: { label: "Added", tone: "positive" },
  removed: { label: "Removed", tone: "negative" },
};

export function DiffView({ comparison: c }: { comparison: DraftComparison }) {
  const [mode, setMode] = useState<"side" | "inline">("side");
  const changed = c.sentences.filter((s) => s.kind !== "unchanged" || s.moved);
  const counts = c.sentence_counts;
  const subjectChanged = c.original_subject !== c.edited_subject;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmented
          label="Comparison view"
          value={mode}
          onChange={setMode}
          options={[
            { value: "side", label: "Side by side" },
            { value: "inline", label: "Inline" },
          ]}
        />
        <div className="flex items-center gap-3 text-[12px] text-slate-500">
          <span className="flex items-center gap-1.5">
            <span className={cn(DEL, "px-1 no-underline")}>removed</span>
          </span>
          <span className="flex items-center gap-1.5">
            <span className={cn(INS, "px-1")}>added</span>
          </span>
          <span>Computed from the two texts — not an AI judgement.</span>
        </div>
      </div>

      {mode === "side" ? (
        <div className="grid gap-3 md:grid-cols-2">
          {(["a", "b"] as const).map((side) => (
            <div key={side} className="min-w-0 rounded-2xl bg-slate-50 p-4">
              <p className="mb-2 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">
                {side === "a" ? "Original AI draft" : `Your version ${c.version_number}`}
              </p>
              <p className="mb-3 text-[14px] font-semibold text-slate-900">
                <Side ops={c.subject_diff} side={side} />
              </p>
              <div className="text-[14px] leading-relaxed whitespace-pre-wrap text-slate-800">
                <Side ops={c.body_diff} side={side} />
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="rounded-2xl bg-slate-50 p-4">
          <p className="mb-3 text-[14px] font-semibold text-slate-900">
            <Inline ops={c.subject_diff} />
          </p>
          <div className="text-[14px] leading-relaxed whitespace-pre-wrap text-slate-800">
            <Inline ops={c.body_diff} />
          </div>
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {[
          ["Subject", subjectChanged ? "Changed" : "Same"],
          ["Wording changed", counts.modified],
          ["Rewritten", counts.rewritten],
          ["Added", counts.added],
          ["Removed", counts.removed],
          ["Moved", counts.moved],
        ].map(([label, value]) => (
          <div key={label as string} className="rounded-2xl bg-slate-50 px-3 py-2.5">
            <p className="text-[11px] font-medium text-slate-500">{label}</p>
            <p className="text-[17px] font-semibold tracking-tight text-slate-900 tabular-nums">
              {value}
            </p>
          </div>
        ))}
      </div>

      {changed.length > 0 && (
        <div className="space-y-2">
          <p className="text-[13px] font-semibold text-slate-900">Sentence by sentence</p>
          <ul className="space-y-2">
            {changed.map((s, i) => (
              <li
                key={i}
                className="rounded-2xl bg-slate-50 px-4 py-3 text-[13.5px] leading-relaxed"
              >
                <div className="mb-1.5 flex flex-wrap items-center gap-2">
                  <StatusBadge
                    label={SENTENCE_META[s.kind].label}
                    tone={SENTENCE_META[s.kind].tone}
                  />
                  {s.moved && (
                    <span className="flex items-center gap-1 text-[12px] text-slate-500">
                      <MoveVertical className="size-3" /> moved
                    </span>
                  )}
                  {s.kind !== "added" && s.kind !== "removed" && s.kind !== "unchanged" && (
                    <span className="text-[12px] text-slate-500 tabular-nums">
                      {Math.round(s.similarity * 100)}% similar
                    </span>
                  )}
                </div>
                {s.diff.length > 0 ? (
                  <Inline ops={s.diff} />
                ) : s.kind === "removed" ? (
                  <span className={DEL}>{s.original}</span>
                ) : s.kind === "added" ? (
                  <span className={INS}>{s.edited}</span>
                ) : (
                  <span>{s.edited}</span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {c.replaced_phrases.length > 0 && (
        <div className="space-y-2">
          <p className="text-[13px] font-semibold text-slate-900">Replaced phrases</p>
          <ul className="flex flex-wrap gap-2">
            {c.replaced_phrases.map((p, i) => (
              <li
                key={i}
                className="flex max-w-full items-center gap-1.5 rounded-full bg-slate-50 px-3 py-1 text-[12.5px]"
              >
                <span className="truncate text-rose-700 line-through">{p.from}</span>
                <ArrowRight className="size-3 shrink-0 text-slate-400" />
                <span className="truncate text-emerald-800">{p.to}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
