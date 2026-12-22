"use client";

import { useState } from "react";
import { RefreshCw } from "lucide-react";
import type { LearningDecision, OutreachLearning, OutreachLearnings } from "@/lib/api/types";
import { formatDateTime } from "@/lib/labels";
import { cn } from "@/lib/utils";

const CARD = "rounded-[24px] bg-white p-5 shadow-[0_1px_3px_rgba(0,0,0,0.06)] sm:p-6";

export const PART_LABEL: Record<string, string> = {
  hook: "Hook",
  angle: "Angle",
  cta: "Call to action",
  subject: "Subject",
  length: "Length",
};

export const DECISION_META: Record<LearningDecision, { label: string; className: string }> = {
  edited: { label: "Edited, then sent", className: "bg-indigo-500/10 text-indigo-700" },
  sent_as_written: { label: "Sent as written", className: "bg-emerald-500/10 text-emerald-700" },
  rejected: { label: "Rejected", className: "bg-rose-500/10 text-rose-700" },
};

export const ICP_LABEL: Record<string, string> = {
  industry: "Industry",
  company_size: "Size",
  geographic_market: "Region",
  funding_stage: "Stage",
  business_model: "Model",
  persona: "Person",
};

export function FeedbackLoop({ data }: { data: OutreachLearnings }) {
  const maxPart = Math.max(1, ...Object.values(data.part_counts));
  return (
    <section className={CARD} aria-labelledby="feedback-loop-title">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2
            id="feedback-loop-title"
            className="flex items-center gap-2 text-[19px] font-semibold tracking-[-0.01em] text-slate-900"
          >
            <RefreshCw className="size-[18px] text-indigo-600" /> Feedback loop
          </h2>
          <p className="mt-1 max-w-3xl text-[13.5px] leading-relaxed text-slate-500">
            Every email you send or reject teaches the next draft. What you change in the hook,
            angle and call to action is captured, stored, and the {data.examples_per_draft} closest
            matches for the next company’s ICP go into Gemini’s prompt.
          </p>
        </div>
        <span className="shrink-0 rounded-full bg-black/[0.05] px-2.5 py-1 text-[11.5px] text-slate-500">
          {data.method_version}
        </span>
      </div>

      <LoopSummary stages={data.stages} />

      <div className="mt-6 grid gap-6 lg:grid-cols-[280px_1fr]">
        <div>
          <h3 className="text-[14px] font-semibold text-slate-900">What you change most</h3>
          <ul className="mt-3 space-y-2.5">
            {Object.entries(PART_LABEL).map(([key, label]) => {
              const n = data.part_counts[key] ?? 0;
              return (
                <li key={key}>
                  <div className="flex justify-between text-[13px]">
                    <span className="text-slate-700">{label}</span>
                    <span className="text-slate-500 tabular-nums">{n}</span>
                  </div>
                  <div className="mt-1 h-1.5 rounded-full bg-black/[0.05]">
                    <div
                      className="h-1.5 rounded-full bg-indigo-500"
                      style={{ width: `${(n / maxPart) * 100}%` }}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        </div>

        <div className="min-w-0">
          <h3 className="text-[14px] font-semibold text-slate-900">Learnings</h3>
          {data.learnings.length === 0 ? (
            <p className="mt-3 text-[14px] text-slate-400">
              None yet. Send or reject a draft and what you changed shows up here.
            </p>
          ) : (
            <ul className="mt-3 space-y-2">
              {data.learnings.map((l) => (
                <LearningRow key={l.id} l={l} />
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}

/** The loop in one sentence, from live counts. Each draft's own path is on its review screen. */
function LoopSummary({ stages }: { stages: OutreachLearnings["stages"] }) {
  const n = Object.fromEntries(stages.map((s) => [s.key, s.count]));
  const plural = (k: number, one: string, many = `${one}s`) => `${k} ${k === 1 ? one : many}`;
  return (
    <div className="mt-4 flex gap-3 rounded-2xl bg-violet-500/[0.06] px-4 py-3 text-[13.5px] text-slate-700">
      <RefreshCw className="mt-0.5 size-4 shrink-0 text-violet-600" />
      <p className="leading-relaxed">
        {n.store === 0 ? (
          <>
            {plural(n.act ?? 0, "draft")} written, none sent or rejected yet, so there’s nothing to
            learn from. Your first decision becomes the first lesson.
          </>
        ) : (
          <>
            <strong className="font-semibold text-slate-900">{plural(n.store, "decision")}</strong> stored
            ({plural(n.capture ?? 0, "edit")} with captured changes).{" "}
            <strong className="font-semibold text-slate-900">{plural(n.retrieve ?? 0, "lesson")}</strong>{" "}
            {n.retrieve === 1 ? "has" : "have"} been reused, {plural(n.apply ?? 0, "time")} in total.
          </>
        )}{" "}
        <span className="text-slate-500">Open any draft to see its path through the loop.</span>
      </p>
    </div>
  );
}

function LearningRow({ l }: { l: OutreachLearning }) {
  const [open, setOpen] = useState(false);
  const meta = DECISION_META[l.decision];
  const icp = Object.entries(l.icp).filter(([, v]) => v);
  return (
    <li className="rounded-2xl bg-black/[0.025] px-4 py-3">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 text-left"
      >
        <span className="font-medium text-slate-900">{l.company_name ?? "Unknown company"}</span>
        <span className={cn("rounded-full px-2 py-0.5 text-[11.5px] font-medium", meta.className)}>
          {meta.label}
        </span>
        <span className="text-[12.5px] text-slate-500 tabular-nums">Delta {l.delta_score}</span>
        {l.changes.length > 0 && (
          <span className="text-[12.5px] text-slate-500">
            Changed: {l.changes.map((c) => PART_LABEL[c.part] ?? c.part).join(", ")}
          </span>
        )}
        <span className="ml-auto text-[12px] text-slate-400">
          {l.times_applied > 0 ? `Used in ${l.times_applied} later draft${l.times_applied === 1 ? "" : "s"} · ` : ""}
          {formatDateTime(l.created_at)}
        </span>
      </button>
      {open && (
        <div className="mt-3 space-y-3 border-t border-black/[0.05] pt-3">
          {icp.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {icp.map(([k, v]) => (
                <span key={k} className="rounded-full bg-white px-2 py-0.5 text-[11.5px] text-slate-600">
                  {ICP_LABEL[k] ?? k}: {v}
                </span>
              ))}
            </div>
          )}
          {l.reason && (
            <p className="text-[13px] text-rose-700">
              <span className="font-medium">Why rejected:</span> {l.reason}
            </p>
          )}
          {l.changes.map((c) => (
            <div key={c.part} className="text-[13px]">
              <p className="font-medium text-slate-800">
                {c.label} <span className="font-normal text-slate-500">· {c.change}</span>
                {c.ask_changed && (
                  <span className="ml-1.5 rounded-full bg-amber-500/10 px-1.5 py-0.5 text-[11px] text-amber-700">
                    different ask
                  </span>
                )}
              </p>
              <div className="mt-1 grid gap-2 sm:grid-cols-2">
                <p className="rounded-xl bg-rose-500/[0.06] px-3 py-2 text-slate-700">
                  <span className="block text-[11px] font-medium text-rose-600">Gemini wrote</span>
                  {c.before ?? "—"}
                </p>
                <p className="rounded-xl bg-emerald-500/[0.07] px-3 py-2 text-slate-700">
                  <span className="block text-[11px] font-medium text-emerald-700">You sent</span>
                  {c.after ?? "—"}
                </p>
              </div>
            </div>
          ))}
          {l.is_test && (
            <p className="text-[12px] text-slate-400">Sent to your test address, not the company.</p>
          )}
        </div>
      )}
    </li>
  );
}
