"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  Check,
  ChevronDown,
  CircleAlert,
  LoaderCircle,
  Mic,
  Pencil,
  RotateCw,
  Send,
  Sparkles,
  Square,
} from "lucide-react";
import { toast } from "sonner";
import { CompanyLogo } from "@/components/shared/company-logo";
import { SectionCard } from "@/components/shared/section-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import type { PipelineRun, RunStep, RunTop, WritingStyle } from "@/lib/api/types";
import type { Tone } from "@/lib/labels";
import { formatDateTime } from "@/lib/labels";
import { cn } from "@/lib/utils";
import { ErrorState, LoadingState } from "./api-states";
import { EmailText, Proof } from "./proof";
import { useDictation } from "./use-dictation";

const message = (err: unknown) =>
  err instanceof ApiError ? err.message : "Something went wrong. Try again.";
const asApiError = (err: unknown) =>
  err instanceof ApiError ? err : new ApiError("network", "Could not load the run.");

/** Opens the run when the page loads, then keeps it up to date (faster while it is working). */
export function useRun() {
  const [data, setData] = useState<PipelineRun | null | undefined>(undefined);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const running = data?.status === "running";

  const call = useCallback(async (request: () => Promise<PipelineRun | null>) => {
    try {
      setData(await request());
      setError(null);
    } catch (err) {
      setError(asApiError(err));
    }
  }, []);
  const refresh = useCallback(() => call(() => api.latestRun()), [call]);

  const opened = useRef(false);
  useEffect(() => {
    if (opened.current) return; // React runs effects twice in development
    opened.current = true;
    void call(api.openRun);
  }, [call]);

  useEffect(() => {
    const timer = setInterval(refresh, running ? 2500 : 10_000);
    return () => clearInterval(timer);
  }, [refresh, running]);

  async function act(request: () => Promise<PipelineRun>) {
    setBusy(true);
    try {
      setData(await request());
    } catch (err) {
      toast.error(message(err));
    } finally {
      setBusy(false);
    }
  }

  return {
    data,
    error,
    busy,
    refresh,
    reopen: () => call(api.openRun),
    start: () => act(api.startRun),
    retry: () => act(api.retryRun),
  };
}

type RunState = ReturnType<typeof useRun>;

export function RunPanel({ run }: { run: RunState }) {
  const { data } = run;
  if (data === undefined)
    return (
      <SectionCard title="Finding companies for you">
        {/* Slow is not broken: it asks again by itself every few seconds. */}
        {run.error && run.error.kind !== "timeout" ? (
          <ErrorState error={run.error} onRetry={run.reopen} />
        ) : (
          <LoadingState label={run.error ? "Still loading…" : "Starting…"} />
        )}
      </SectionCard>
    );
  if (data === null)
    return (
      <SectionCard title="Find companies that fit">
        <Button size="lg" onClick={run.start} disabled={run.busy}>
          Find companies
        </Button>
      </SectionCard>
    );
  return (
    <>
      {data.status !== "ready" && <Progress run={data} state={run} />}
      {data.status !== "running" && data.top.length > 0 && <TopCompanies run={data} state={run} />}
      {data.earlier.length > 0 && <EarlierCompanies run={data} state={run} />}
      {data.companies.length > 0 && <AllCompanies run={data} />}
    </>
  );
}

// ---------------------------------------------------------------- while it works

const STEPS: { key: RunStep; label: string; count?: (r: PipelineRun) => string }[] = [
  { key: "find", label: "Find companies like your best customers", count: (r) => `${r.found}` },
  { key: "research", label: "Read their websites", count: (r) => `${r.read} of ${r.found}` },
  { key: "fit", label: "Check who fits your ICP", count: (r) => `${r.checked} of ${r.read}` },
  { key: "contacts", label: "Pick the top 3 and find who to email" },
  { key: "drafts", label: "Write an email to each" },
];

function Progress({ run, state }: { run: PipelineRun; state: RunState }) {
  const now = STEPS.findIndex((s) => s.key === run.step);
  const failed = run.status === "failed";
  return (
    <SectionCard
      title={failed ? "The run stopped" : "Finding companies for you"}
      description={
        failed ? undefined : "This takes a few minutes. You can leave this page; it keeps going."
      }
      action={
        failed && (
          <Button size="sm" onClick={state.retry} disabled={state.busy}>
            <RotateCw /> Continue
          </Button>
        )
      }
    >
      {failed && (
        <p role="alert" className="mb-4 flex items-start gap-2 text-[15px] text-rose-700">
          <CircleAlert className="mt-0.5 size-5 shrink-0" /> {run.error}
        </p>
      )}
      <ol className="space-y-1">
        {STEPS.map((s, i) => {
          const done = i < now;
          const active = i === now;
          return (
            <li
              key={s.key}
              aria-current={active ? "step" : undefined}
              className={cn(
                "flex items-center gap-3.5 rounded-2xl px-3 py-2.5",
                active && !failed && "bg-blue-500/[0.07]",
              )}
            >
              <span
                className={cn(
                  "flex size-8 shrink-0 items-center justify-center rounded-full text-[14px] font-semibold",
                  done && "bg-emerald-500 text-white",
                  active && (failed ? "bg-rose-100 text-rose-700" : "bg-blue-600 text-white"),
                  i > now && "bg-slate-100 text-slate-500",
                )}
              >
                {done ? (
                  <Check className="size-4.5" />
                ) : active && !failed ? (
                  <LoaderCircle className="size-4.5 animate-spin" />
                ) : (
                  i + 1
                )}
              </span>
              <span
                className={cn(
                  "flex-1 text-[16px]",
                  i > now ? "text-slate-500" : "font-medium text-slate-900",
                )}
              >
                {s.label}
              </span>
              {s.count && i <= now && run.found > 0 && (
                <span className="text-[15px] text-slate-600 tabular-nums">{s.count(run)}</span>
              )}
            </li>
          );
        })}
      </ol>
    </SectionCard>
  );
}

// ---------------------------------------------------------------- the result

function TopCompanies({ run, state }: { run: PipelineRun; state: RunState }) {
  const n = run.top.length;
  const [learning, setLearning] = useState(false);

  /** After an email goes out, the agent studies what was changed in it. */
  async function learn() {
    setLearning(true);
    try {
      await api.learnStyle();
    } catch {
      // Not lost: the next email sent, or the next search, learns from this one too.
    } finally {
      await state.refresh();
      setLearning(false);
    }
  }

  return (
    <SectionCard
      title={
        n === 1 ? "The company that best fits your ICP" : `Top ${n} companies that fit your ICP`
      }
      description={
        run.all_sent
          ? "All emails are sent. The agent now reads the replies and books the meetings."
          : "Change each email until it sounds like you, then send it. The agent learns from your changes."
      }
      action={
        run.all_sent && (
          <Button asChild size="sm">
            <Link href="/conversations">See replies</Link>
          </Button>
        )
      }
    >
      {run.notes.map((note) => (
        <p key={note} className="mb-3 text-[14.5px] text-amber-800">
          {note}
        </p>
      ))}
      <ol className="divide-y divide-slate-200/80">
        {run.top.map((t, i) => (
          <TopRow
            key={t.company_id}
            top={t}
            rank={i + 1}
            canSend={run.company_email_set}
            onChange={state.refresh}
            onSent={learn}
          />
        ))}
      </ol>
      <YourStyle style={run.style} learning={learning} />
    </SectionCard>
  );
}

/** The top companies of earlier searches. A new search adds to them, it never replaces them. */
function EarlierCompanies({ run, state }: { run: PipelineRun; state: RunState }) {
  return (
    <SectionCard
      title="Top companies from earlier searches"
      description="They stay here when you find more companies."
    >
      <ol className="divide-y divide-slate-200/80">
        {run.earlier.map((t, i) => (
          <TopRow
            key={t.company_id}
            top={t}
            rank={run.top.length + i + 1}
            canSend={run.company_email_set}
            onChange={state.refresh}
            onSent={async () => {
              await api.learnStyle().catch(() => {}); // the next email sent learns from this one too
              await state.refresh();
            }}
          />
        ))}
      </ol>
    </SectionCard>
  );
}

function draftState(t: RunTop): { label: string; tone: Tone } {
  if (!t.draft_status) return { label: "No draft", tone: "warning" };
  if (t.draft_status === "sent") return { label: "Sent", tone: "positive" };
  if (t.draft_status === "failed") return { label: "Not sent", tone: "negative" };
  if (t.draft_status === "rejected") return { label: "Rejected", tone: "neutral" };
  if (t.draft_status === "ready_to_send") return { label: "Approved", tone: "info" };
  return { label: t.version ? "Changed, waiting for you" : "Waiting for you", tone: "warning" };
}

function TopRow({
  top: t,
  rank,
  canSend,
  onChange,
  onSent,
}: {
  top: RunTop;
  rank: number;
  canSend: boolean;
  onChange: () => Promise<void>;
  onSent: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const s = draftState(t);
  return (
    <li className="py-5 first:pt-1 last:pb-0">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <span className="w-5 text-center text-[17px] font-semibold text-slate-500 tabular-nums">
          {rank}
        </span>
        <CompanyLogo id={t.company_id} name={t.name} />
        <div className="min-w-0 flex-1 basis-48">
          <Link
            href={`/companies/${t.company_id}`}
            className="text-[18px] font-semibold text-slate-900 hover:underline"
          >
            {t.name}
          </Link>
          <p className="truncate text-[15px] text-slate-600">
            {t.contact_name
              ? `${t.contact_name}${t.contact_title ? `, ${t.contact_title}` : ""}`
              : t.domain}
          </p>
        </div>
        <span className="text-[15px] text-slate-700">
          <b className="text-[19px] font-semibold text-slate-900 tabular-nums">{t.score ?? "—"}</b>{" "}
          / 100 fit
        </span>
        {t.in_my_style && <StatusBadge label="In your style" tone="info" />}
        <StatusBadge label={s.label} tone={s.tone} />
        {t.draft_id && (
          <Button variant="outline" size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "Close" : t.draft_status === "sent" ? "Read email" : "Review email"}
            <ChevronDown className={cn("transition-transform", open && "rotate-180")} />
          </Button>
        )}
      </div>
      {open && t.draft_id && (
        <DraftReview
          key={t.draft_id}
          top={t}
          canSend={canSend}
          onChange={onChange}
          onSent={onSent}
        />
      )}
    </li>
  );
}

function DraftReview({
  top: t,
  canSend,
  onChange,
  onSent,
}: {
  top: RunTop;
  canSend: boolean;
  onChange: () => Promise<void>;
  onSent: () => Promise<void>;
}) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"note" | "edit" | "send" | "style" | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [editing, setEditing] = useState<{ subject: string; body: string; base: number } | null>(
    null,
  );
  const mic = useDictation(note, setNote, (problem) => toast.error(problem));
  const sent = t.draft_status === "sent";
  const id = t.draft_id!;

  async function run(kind: "note" | "edit" | "send" | "style", request: () => Promise<unknown>) {
    mic.cancel();
    setBusy(kind);
    try {
      await request();
      setConfirming(false);
    } catch (err) {
      toast.error(message(err));
    } finally {
      await onChange();
      setBusy(null);
    }
  }

  return (
    <div className="mt-4 grid gap-x-8 gap-y-6 sm:ml-9 lg:grid-cols-[minmax(0,1fr)_17rem]">
      <div className="min-w-0 space-y-4">
        {t.why && (
          <p className="max-w-3xl text-[15px] leading-relaxed text-slate-700">
            <b className="font-semibold text-slate-900">Why it fits.</b> {t.why}
          </p>
        )}
        {t.disagreement !== null && <Disagreement score={t.disagreement} times={t.times_changed} />}
        {t.can_restyle && !editing && (
          <div className="flex max-w-3xl flex-wrap items-center gap-3 rounded-2xl bg-blue-500/[0.07] px-5 py-3.5">
            <p className="min-w-0 flex-1 basis-60 text-[15px] text-slate-900">
              The agent knows your style better since it wrote this.
            </p>
            <Button
              size="sm"
              disabled={busy !== null}
              onClick={() =>
                run("style", async () => {
                  await api.draftRestyle(id);
                  toast.success("Written again in your style.");
                })
              }
            >
              {busy === "style" ? <LoaderCircle className="animate-spin" /> : <Sparkles />}
              {busy === "style" ? "Writing…" : "Write it in my style"}
            </Button>
          </div>
        )}
        {editing ? (
          <form
            className="max-w-3xl space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              void run("edit", async () => {
                const r = await api.draftEdit(id, {
                  subject: editing.subject,
                  body: editing.body,
                  base_version: editing.base,
                });
                setEditing(null);
                toast.success(`Saved. Disagreement score: ${r.disagreement}/10.`);
              });
            }}
          >
            <label className="block space-y-1.5 text-[15px] font-semibold text-slate-900">
              <span>Subject</span>
              <Input
                value={editing.subject}
                onChange={(e) => setEditing({ ...editing, subject: e.target.value })}
                maxLength={200}
                required
                disabled={busy !== null}
              />
            </label>
            <label className="block space-y-1.5 text-[15px] font-semibold text-slate-900">
              <span>Email</span>
              <Textarea
                value={editing.body}
                onChange={(e) => setEditing({ ...editing, body: e.target.value })}
                maxLength={8000}
                rows={12}
                required
                disabled={busy !== null}
              />
            </label>
            <div className="flex flex-wrap gap-3">
              <Button
                type="submit"
                disabled={
                  busy !== null ||
                  !editing.subject.trim() ||
                  !editing.body.trim() ||
                  (editing.subject.trim() === t.subject && editing.body.trim() === t.body)
                }
              >
                {busy === "edit" ? <LoaderCircle className="animate-spin" /> : <Check />}
                {busy === "edit" ? "Saving…" : "Save changes"}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={busy !== null}
                onClick={() => setEditing(null)}
              >
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <article className="max-w-3xl rounded-2xl bg-slate-50 px-5 py-4">
            <p className="text-[16px] font-semibold text-slate-900">{t.subject}</p>
            <EmailText body={t.body ?? ""} proof={t.proof} />
          </article>
        )}
        {!editing && <Proof items={t.proof} />}
        {!sent && !editing && t.draft_status !== "rejected" && (
          <div className="max-w-3xl space-y-3">
            <label
              htmlFor={`note-${id}`}
              className="block text-[15px] font-semibold text-slate-900"
            >
              What should change?
            </label>
            <div className="relative">
              <Textarea
                id={`note-${id}`}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                maxLength={4000}
                rows={2}
                placeholder={
                  mic.listening ? "Listening…" : "Make it shorter and ask for 15 minutes."
                }
                disabled={busy !== null}
                readOnly={mic.listening}
                className="pr-14"
              />
              <Button
                size="icon"
                className="absolute right-2 bottom-2"
                aria-label="Ask the agent to make this change"
                title="Ask the agent to make this change"
                disabled={!note.trim() || busy !== null}
                onClick={() =>
                  run("note", async () => {
                    const r = await api.draftFeedback(id, note);
                    setNote("");
                    if (r.action === "change") toast.success(r.result);
                    else toast.warning(r.result);
                  })
                }
              >
                {busy === "note" ? <LoaderCircle className="animate-spin" /> : <Send />}
              </Button>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <Button
                variant={mic.listening ? "destructive" : "outline"}
                disabled={busy !== null}
                onClick={mic.toggle}
              >
                {mic.listening ? <Square /> : <Mic />}
                {mic.listening ? "Stop" : "Speak"}
              </Button>
              <span role="status" className="sr-only">
                {mic.listening ? "Listening" : ""}
              </span>
              <Button
                variant="outline"
                disabled={busy !== null}
                onClick={() => {
                  mic.cancel();
                  setEditing({ subject: t.subject ?? "", body: t.body ?? "", base: t.version });
                }}
              >
                <Pencil /> Edit the email
              </Button>
              <Button
                disabled={!canSend || busy !== null}
                onClick={() =>
                  confirming
                    ? run("send", async () => {
                        await api.sendFinal(id);
                        toast.success(
                          `Sent to ${t.name}. The agent is learning from your changes.`,
                        );
                        void onSent();
                      })
                    : setConfirming(true)
                }
                onBlur={() => setConfirming(false)}
              >
                {busy === "send" ? <LoaderCircle className="animate-spin" /> : <Send />}
                {busy === "send"
                  ? "Sending…"
                  : confirming
                    ? `Yes, send to ${t.name}`
                    : "Approve and send"}
              </Button>
              {!canSend && (
                <span className="text-[14px] text-slate-600">
                  Sending is off until the company email address is added.
                </span>
              )}
            </div>
          </div>
        )}
      </div>
      <History items={t.history} />
    </div>
  );
}

/** What the agent has learned about how I write. Every new draft follows it. */
function YourStyle({ style, learning }: { style: WritingStyle | null; learning: boolean }) {
  return (
    <section aria-labelledby="your-style" className="mt-6 rounded-2xl bg-slate-50 px-5 py-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3
          id="your-style"
          className="flex items-center gap-2 text-[17px] font-semibold text-slate-900"
        >
          <Sparkles className="size-4.5 text-blue-600" /> What the agent learned from you
        </h3>
        <p role="status" className="flex items-center gap-2 text-[14.5px] text-slate-600">
          {learning ? (
            <>
              <LoaderCircle className="size-4 animate-spin" /> Learning from your last email…
            </>
          ) : (
            style &&
            `From ${style.learned_from} email${style.learned_from === 1 ? "" : "s"} you sent`
          )}
        </p>
      </div>
      {style ? (
        <>
          <ul className="mt-3 list-disc space-y-1.5 pl-5 text-[15.5px] text-slate-800">
            {style.rules.map((rule) => (
              <li key={rule}>{rule}</li>
            ))}
          </ul>
          <p className="mt-3 text-[14.5px] text-slate-600">Every new draft follows this.</p>
        </>
      ) : (
        !learning && (
          <p className="mt-2 text-[15px] text-slate-600">
            Nothing yet. Change an email and send it, and your style shows up here.
          </p>
        )
      )}
    </section>
  );
}

/** What was asked for and changed, newest first. */
function History({ items }: { items: RunTop["history"] }) {
  return (
    <aside aria-label="History of changes" className="lg:border-l lg:border-slate-200 lg:pl-6">
      <h4 className="text-[15px] font-semibold text-slate-900">History of changes</h4>
      {items.length === 0 ? (
        <p className="mt-2 text-[14.5px] text-slate-600">No changes yet.</p>
      ) : (
        <ol className="mt-3 max-h-[28rem] space-y-4 overflow-y-auto">
          {items.map((h) => (
            <li key={`${h.kind}-${h.at}`} className="text-[14.5px] leading-relaxed text-slate-800">
              <p className="break-words">
                {h.kind === "asked"
                  ? `You asked: “${h.text}”`
                  : h.kind === "rewritten"
                    ? "The agent changed the email"
                    : "You edited the email"}
              </p>
              <time dateTime={h.at} className="text-[13px] text-slate-500">
                {formatDateTime(h.at)}
              </time>
            </li>
          ))}
        </ol>
      )}
    </aside>
  );
}

/** How much the AI's email had to be changed. Shown only once it was. */
function Disagreement({ score, times }: { score: number; times: number }) {
  const [tone, meaning] =
    score <= 3
      ? ["bg-emerald-500", "Small improvements needed"]
      : score <= 6
        ? ["bg-amber-500", "Medium improvements needed"]
        : ["bg-rose-500", "Very large improvement needed"];
  return (
    <div className="max-w-3xl">
      <p className="flex flex-wrap items-baseline gap-x-2 text-[15px] text-slate-700">
        <span className="font-semibold text-slate-900">Disagreement score {score}/10</span>
        {meaning}. Changed {times} time{times === 1 ? "" : "s"}.
      </p>
      <div aria-hidden className="mt-1.5 h-2 overflow-hidden rounded-full bg-slate-200">
        <div className={cn("h-full rounded-full", tone)} style={{ width: `${score * 10}%` }} />
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- everything it looked at

function AllCompanies({ run }: { run: PipelineRun }) {
  const top = new Set(run.top.map((t) => t.company_id));
  return (
    <details className="group rounded-[24px] bg-white shadow-[var(--shadow-card)]">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-4 rounded-[24px] px-6 py-5 text-[17px] font-semibold text-slate-900 [&::-webkit-details-marker]:hidden">
        All {run.found} companies
        <ChevronDown className="size-5 text-slate-500 transition-transform group-open:rotate-180" />
      </summary>
      <ul className="divide-y divide-slate-200/80 px-6 pb-5">
        {run.companies.map((c) => (
          <li key={c.company_id} className="flex items-center gap-4 py-3">
            <Link
              href={`/companies/${c.company_id}`}
              className="min-w-0 flex-1 truncate text-[16px] font-medium text-slate-900 hover:underline"
            >
              {c.name}
              <span className="ml-2 text-[14px] font-normal text-slate-500">{c.domain}</span>
            </Link>
            {top.has(c.company_id) && <StatusBadge label="Top fit" tone="positive" />}
            <span className="shrink-0 text-[15px] text-slate-700 tabular-nums">
              {c.score !== null
                ? `${c.score} / 100`
                : !c.read
                  ? run.status === "running" && ["find", "research"].includes(run.step)
                    ? "Reading…"
                    : "Website could not be read"
                  : run.status === "running"
                    ? "Checking…"
                    : "Not enough information"}
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}
