"use client";

import Link from "next/link";
import { useState } from "react";
import { ChevronDown, CornerDownRight, History, PenLine, Share2, Sparkles } from "lucide-react";
import { SectionCard } from "@/components/shared/section-card";
import { ErrorState, LoadingState } from "@/components/live/api-states";
import { api } from "@/lib/api/endpoints";
import type { CapturedChange, DraftDetail, DraftLoop, LearningDecision } from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import { formatDateTime } from "@/lib/labels";
import { cn } from "@/lib/utils";
import { DECISION_META, ICP_LABEL, PART_LABEL } from "./feedback-loop";

/**
 * One draft's real path through the feedback loop, read from stored rows:
 * what it learned from → how it was written → what it taught → who it passed that on to.
 */
export function DraftLoopTrace({ draft }: { draft: DraftDetail }) {
  // Refetch when a send or reject adds a round.
  const key = `draft-loop:${draft.id}:${draft.status}:${draft.sends.length}`;
  const loop = useApi(key, (s) => api.draftLoop(draft.id, s));
  return (
    <SectionCard
      title="How this draft learns"
    >
      {loop.status === "loading" && <LoadingState />}
      {loop.status === "error" && <ErrorState error={loop.error} onRetry={loop.reload} />}
      {loop.status === "success" && <Trace data={loop.data} />}
    </SectionCard>
  );
}

function Trace({ data }: { data: DraftLoop }) {
  if (!data.learns) {
    return (
      <Muted>
        Test drafts aren’t used for learning.
      </Muted>
    );
  }
  return (
    <ol className="relative space-y-6 border-l border-dashed border-violet-300/70 pl-6">
      <Step icon={History} title="Learned from" note={`${data.inputs.length} past decision${data.inputs.length === 1 ? "" : "s"}`}>
        {data.inputs.length === 0 ? (
          <Muted>
            {data.target_icp
              ? "No earlier decisions on other companies existed yet, so Gemini wrote this one without examples."
              : "Written before the feedback loop existed."}
          </Muted>
        ) : (
          <ul className="space-y-2">
            {data.inputs.map((i, n) => (
              <li key={i.learning_id ?? n} className="rounded-2xl bg-black/[0.025] px-4 py-3">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <span className="text-[12px] font-semibold text-slate-400 tabular-nums">#{n + 1}</span>
                  <span className="font-medium text-slate-900">{i.company ?? "Another company"}</span>
                  <Decision value={i.decision} />
                  {i.relevance !== null && (
                    <span className="text-[12.5px] text-slate-500 tabular-nums">
                      {Math.round(i.relevance * 100)}% ICP match
                    </span>
                  )}
                </div>
                {i.matched.length > 0 && (
                  <p className="mt-1 text-[12.5px] text-slate-500">
                    Same {i.matched.map((m) => (ICP_LABEL[m] ?? m).toLowerCase()).join(", ")}
                  </p>
                )}
                {i.reason && <p className="mt-1 text-[13px] text-rose-700">“{i.reason}”</p>}
                {i.changes.length > 0 && <Changes changes={i.changes} label="What you changed there" />}
              </li>
            ))}
          </ul>
        )}
      </Step>

      <Step icon={PenLine} title="Written" note={formatDateTime(data.generated_at)}>
        <p className="text-[13.5px] text-slate-600">
          {data.model_name} · prompt {data.prompt_version}
          {data.inputs.length > 0 &&
            ` · told to follow the ${data.inputs.length === 1 ? "lesson" : `${data.inputs.length} lessons`} above, closest ICP first`}
        </p>
        {data.instructions && (
          <p className="mt-1 text-[13.5px] text-slate-600">Your instructions: “{data.instructions}”</p>
        )}
        {data.target_icp && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {Object.entries(data.target_icp)
              .filter(([, v]) => v)
              .map(([k, v]) => (
                <span key={k} className="rounded-full bg-violet-500/[0.08] px-2 py-0.5 text-[11.5px] text-violet-800">
                  {ICP_LABEL[k] ?? k}: {v}
                </span>
              ))}
          </div>
        )}
      </Step>

      <Step icon={Sparkles} title="Taught" note={data.rounds.length ? `${data.rounds.length} round${data.rounds.length === 1 ? "" : "s"}` : undefined}>
        {data.rounds.length === 0 ? (
          <Muted>
            Nothing yet. When you send or reject this draft, what you changed is saved here as a lesson.
          </Muted>
        ) : (
          <ul className="space-y-2">
            {data.rounds.map((r, n) => (
              <li key={r.learning_id} className="rounded-2xl bg-black/[0.025] px-4 py-3">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <span className="font-medium text-slate-900">Round {r.round}</span>
                  <Decision value={r.decision} />
                  <span className="text-[12px] text-slate-400">{formatDateTime(r.created_at)}</span>
                  {n === data.rounds.length - 1 && data.rounds.length > 1 && (
                    <span className="text-[12px] text-indigo-600">the one later drafts use</span>
                  )}
                </div>
                <Delta value={r.delta_score} />
                {r.reason && <p className="mt-1 text-[13px] text-rose-700">“{r.reason}”</p>}
                {r.changes.length > 0 && <Changes changes={r.changes} label="Captured changes" open />}
              </li>
            ))}
          </ul>
        )}
      </Step>

      <Step icon={Share2} title="Passed on" note={data.reused_by.length ? `${data.reused_by.length} later draft${data.reused_by.length === 1 ? "" : "s"}` : undefined}>
        {data.reused_by.length === 0 ? (
          <Muted>
            {data.rounds.length
              ? "No later draft has used this lesson yet. It’s offered to the next companies with a close ICP."
              : "Once this draft teaches something, later drafts that use it appear here."}
          </Muted>
        ) : (
          <ul className="space-y-1.5">
            {data.reused_by.map((u) => (
              <li key={`${u.draft_id}:${u.round}`} className="flex flex-wrap items-center gap-2 text-[13.5px]">
                <CornerDownRight className="size-3.5 text-slate-400" />
                <Link href={`/outreach/${u.draft_id}`} className="font-medium text-indigo-700 hover:underline">
                  {u.company_name ?? "A later draft"}
                </Link>
                <span className="text-slate-500">
                  used round {u.round}
                  {u.relevance !== null && ` · ${Math.round(u.relevance * 100)}% ICP match`}
                </span>
                <span className="text-[12px] text-slate-400">{formatDateTime(u.created_at)}</span>
              </li>
            ))}
          </ul>
        )}
      </Step>
    </ol>
  );
}

function Step({
  icon: Icon,
  title,
  note,
  children,
}: {
  icon: typeof History;
  title: string;
  note?: string;
  children: React.ReactNode;
}) {
  return (
    <li className="relative">
      <span className="absolute top-0 -left-[37px] flex size-[26px] items-center justify-center rounded-full bg-white ring-1 ring-violet-300">
        <Icon className="size-3.5 text-violet-600" strokeWidth={2.2} />
      </span>
      <p className="text-[14.5px] font-semibold text-slate-900">
        {title}
        {note && <span className="ml-2 text-[12.5px] font-normal text-slate-400">{note}</span>}
      </p>
      <div className="mt-2">{children}</div>
    </li>
  );
}

function Muted({ children }: { children: React.ReactNode }) {
  return <p className="text-[13.5px] text-slate-400">{children}</p>;
}

function Decision({ value }: { value: string }) {
  const meta = DECISION_META[value as LearningDecision];
  if (!meta) return null;
  return (
    <span className={cn("rounded-full px-2 py-0.5 text-[11.5px] font-medium", meta.className)}>{meta.label}</span>
  );
}

/** 0 = sent untouched; 100 = rejected or fully rewritten. */
function Delta({ value }: { value: number }) {
  return (
    <div className="mt-2 flex items-center gap-3">
      <span className="w-[86px] text-[12.5px] text-slate-500">Delta {value}</span>
      <div className="h-1.5 flex-1 rounded-full bg-black/[0.06]">
        <div
          className={cn("h-1.5 rounded-full", value >= 70 ? "bg-rose-500" : value >= 25 ? "bg-amber-500" : "bg-emerald-500")}
          style={{ width: `${Math.max(value, 2)}%` }}
        />
      </div>
    </div>
  );
}

function Changes({ changes, label, open = false }: { changes: CapturedChange[]; label: string; open?: boolean }) {
  const [show, setShow] = useState(open);
  return (
    <div className="mt-2">
      <button
        type="button"
        onClick={() => setShow((s) => !s)}
        aria-expanded={show}
        className="flex items-center gap-1 text-[12.5px] font-medium text-slate-600 hover:text-slate-900"
      >
        <ChevronDown className={cn("size-3.5 transition-transform", !show && "-rotate-90")} />
        {label}: {changes.map((c) => PART_LABEL[c.part] ?? c.part).join(", ")}
      </button>
      {show && (
        <ul className="mt-2 space-y-2">
          {changes.map((c) => (
            <li key={c.part} className="text-[13px]">
              <p className="text-slate-700">
                <span className="font-medium">{c.label}</span> · {c.change}
                {c.ask_changed && <span className="ml-1.5 text-amber-700">(different ask)</span>}
              </p>
              <p className="mt-0.5 text-slate-500 line-through decoration-rose-300">{c.before ?? "—"}</p>
              <p className="text-slate-800">{c.after ?? "—"}</p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
