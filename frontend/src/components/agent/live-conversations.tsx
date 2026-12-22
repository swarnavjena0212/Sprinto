"use client";

import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import {
  Bot,
  CalendarCheck,
  CircleCheck,
  Hand,
  Inbox,
  Mail,
  MessagesSquare,
  RefreshCw,
  Video,
} from "lucide-react";
import { EmptyState, ErrorState, LoadingState } from "@/components/live/api-states";
import { LiveHero } from "@/components/shared/live-hero";
import { SectionCard } from "@/components/shared/section-card";
import { StatTile, type StatTone } from "@/components/shared/stat-tile";
import { StatusBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import type {
  AgentConfig,
  AgentState,
  Conversation,
  ConversationDetail,
  Conversations,
  OfferedSlot,
  PipelineStage,
  ThreadEvent,
  ThreadStage,
} from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import type { Tone } from "@/lib/labels";
import { plain } from "@/lib/plain";
import { cn } from "@/lib/utils";

// ---------------------------------------------------------------------------- labels

const STAGE: Record<ThreadStage, { label: string; tone: Tone }> = {
  awaiting_reply: { label: "Waiting for a reply", tone: "info" },
  times_offered: { label: "Times offered", tone: "info" },
  booked: { label: "Meeting booked", tone: "positive" },
  not_interested: { label: "Not interested", tone: "neutral" },
  no_reply: { label: "No reply", tone: "neutral" },
  handed_off: { label: "Needs you", tone: "warning" },
  superseded: { label: "Replaced", tone: "neutral" },
};

const CRM: Record<PipelineStage, string> = {
  contacted: "Contacted",
  interested: "Interested",
  meeting_booked: "Meeting booked",
  not_interested: "Not interested",
  no_reply: "No reply",
  needs_follow_up: "Needs follow-up",
};

const ACTIVE: ThreadStage[] = ["awaiting_reply", "times_offered"];

type GroupKey = "progress" | "booked" | "needs" | "closed";
const GROUPS: {
  key: GroupKey;
  label: string;
  icon: typeof Mail;
  tone: StatTone;
  stages: ThreadStage[];
  empty: string;
}[] = [
  {
    key: "progress",
    label: "In progress",
    icon: Bot,
    tone: "blue",
    stages: ACTIVE,
    empty: "No conversation is in progress.",
  },
  {
    key: "booked",
    label: "Meetings booked",
    icon: CalendarCheck,
    tone: "green",
    stages: ["booked"],
    empty: "No meeting is booked yet.",
  },
  {
    key: "needs",
    label: "Needs you",
    icon: Hand,
    tone: "orange",
    stages: ["handed_off"],
    empty: "Nothing needs you.",
  },
  {
    key: "closed",
    label: "Closed",
    icon: Inbox,
    tone: "gray",
    stages: ["not_interested", "no_reply"],
    empty: "No conversation is closed.",
  },
];

const WHEN = new Intl.DateTimeFormat("en-IN", {
  weekday: "short",
  day: "numeric",
  month: "short",
  hour: "numeric",
  minute: "2-digit",
  timeZone: "Asia/Kolkata",
});
const when = (iso: string) => WHEN.format(new Date(iso));

const DAY = new Intl.DateTimeFormat("en-IN", {
  weekday: "short",
  day: "numeric",
  month: "short",
  timeZone: "Asia/Kolkata",
});
const TIME = new Intl.DateTimeFormat("en-IN", {
  hour: "numeric",
  minute: "2-digit",
  timeZone: "Asia/Kolkata",
});
const part = (iso: string, options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-IN", { ...options, timeZone: "Asia/Kolkata" }).format(new Date(iso));
const day = (iso: string) => DAY.format(new Date(iso));
const time = (iso: string, plusMinutes = 0) =>
  TIME.format(new Date(new Date(iso).getTime() + plusMinutes * 60_000));
const words = (v: string) => {
  const t = v.replaceAll("_", " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
};
const sameTime = (a: string, b: string | null) =>
  !!b && new Date(a).getTime() === new Date(b).getTime();

function waitingText(iso: string) {
  const h = Math.round((new Date(iso).getTime() - Date.now()) / 3_600_000);
  if (h <= 0) return "follow-up window has passed";
  return h >= 48 ? `waits ${Math.round(h / 24)} more days` : `waits ${h} more h`;
}

// ---------------------------------------------------------------------------- page

export function LiveConversations() {
  const [override, setOverride] = useState<Conversations | null>(null);
  const [running, setRunning] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const [group, setGroup] = useState<GroupKey | null>(null);
  const details = useRef<HTMLDivElement>(null);
  const list = useApi("agent-conversations", (s) => api.conversations(s));
  const data = override ?? list.data;

  // The agent works by itself, so the page follows it without a click.
  useEffect(() => {
    const controller = new AbortController();
    const timer = setInterval(() => {
      api.conversations(controller.signal).then(
        (d) => !controller.signal.aborted && setOverride(d),
        () => {}, // the next look tries again
      );
    }, 4000);
    return () => {
      clearInterval(timer);
      controller.abort();
    };
  }, []);

  const run = async () => {
    setRunning(true);
    try {
      const r = await api.runReplyAgent();
      setOverride(r.threads);
      if (r.errors.length) toast.error(r.errors[0]);
      else
        toast.success(
          r.replies_processed || r.timed_out
            ? `Handled ${r.replies_processed} repl${r.replies_processed === 1 ? "y" : "ies"}` +
                (r.timed_out
                  ? `, ${r.timed_out} follow-up window${r.timed_out === 1 ? "" : "s"} closed`
                  : "")
            : "No new replies",
        );
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not run the reply agent.");
    } finally {
      setRunning(false);
    }
  };

  const items = data?.items ?? [];
  const shown = GROUPS.find((g) => g.key === group);
  const selected = items.find((t) => t.id === openId) ?? items[0] ?? null;

  return (
    <div className="space-y-6">
      <LiveHero
        icon={MessagesSquare}
        glyph="glyph-indigo"
        section="Conversations"
        title="From reply to"
        accent="meeting"
        actions={
          <Button onClick={run} disabled={running} className="gap-2">
            <RefreshCw className={cn("size-4", running && "animate-spin")} />
            {running ? "Reading replies…" : "Check replies now"}
          </Button>
        }
      >
        The agent reads each reply and books the meeting. If it is unsure, it asks you.
      </LiveHero>

      {data && <SetupNote config={data.config} />}

      {data && (
        <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
          {GROUPS.map((g) => {
            const count = items.filter((t) => g.stages.includes(t.stage)).length;
            return (
              <button
                key={g.key}
                type="button"
                aria-expanded={group === g.key}
                aria-label={`${g.label}: ${count}. Show the companies`}
                onClick={() => setGroup(group === g.key ? null : g.key)}
                className={cn(
                  "cursor-pointer rounded-[24px] text-left outline-none focus-visible:ring-4 focus-visible:ring-ring/40",
                  group === g.key && "ring-2 ring-indigo-600",
                )}
              >
                <StatTile
                  label={g.label}
                  value={count}
                  icon={g.icon}
                  tone={g.tone}
                  className="h-full"
                />
              </button>
            );
          })}
        </div>
      )}

      {data && shown && (
        <GroupList
          title={shown.label}
          empty={shown.empty}
          items={items.filter((t) => shown.stages.includes(t.stage))}
          onOpen={(id) => {
            setOpenId(id);
            details.current?.scrollIntoView({ behavior: "smooth", block: "start" });
          }}
        />
      )}

      {list.status === "loading" && !data && <LoadingState />}
      {list.status === "error" && !data && <ErrorState error={list.error} onRetry={list.reload} />}
      {data && items.length === 0 && (
        <EmptyState title="No conversations yet">
          A conversation starts when you send an email.
        </EmptyState>
      )}

      {items.length > 0 && (
        <div
          ref={details}
          className="grid scroll-mt-24 items-start gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]"
        >
          <SectionCard title="Prospects">
            <ul className="-mx-2 space-y-1">
              {items.map((t) => (
                <ConversationRow
                  key={t.id}
                  t={t}
                  active={selected?.id === t.id}
                  onClick={() => setOpenId(t.id)}
                />
              ))}
            </ul>
          </SectionCard>
          {selected && (
            <ConversationDetailCard
              key={`${selected.id}:${selected.updated_at}`}
              id={selected.id}
              onChanged={() => {
                setOverride(null);
                list.reload();
              }}
            />
          )}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------- pieces

function SetupNote({ config }: { config: AgentConfig }) {
  if (config.replies_configured && config.ai_configured) return null;
  return (
    <div className="rounded-xl border border-amber-500/30 bg-amber-500/[0.06] p-4 text-[13px] text-amber-900">
      <p className="font-medium">The agent can&apos;t read replies yet.</p>
      {!config.replies_configured && <p className="mt-1">{plain(config.setup ?? "")}</p>}
      {!config.ai_configured && (
        <p className="mt-1">The Gemini API key is not set, so replies can&apos;t be sorted.</p>
      )}
      <p className="mt-1 text-amber-800/80">
        Follow-up windows still run: silent conversations close or come back to you on time.
      </p>
    </div>
  );
}

/** What is happening with one company, in a sentence. */
function happening(t: Conversation): string {
  if (t.meeting_start && t.stage === "booked") return `Meeting on ${when(t.meeting_start)} IST`;
  if (t.stage === "awaiting_reply")
    return `Waiting for ${t.prospect_name.split(" ")[0]} to reply to the email`;
  if (t.stage === "times_offered")
    return `Times sent. Waiting for ${t.prospect_name.split(" ")[0]} to pick one`;
  return t.outcome_note ? plain(t.outcome_note) : STAGE[t.stage].label;
}

/** The companies behind one of the four numbers. */
function GroupList({
  title,
  empty,
  items,
  onOpen,
}: {
  title: string;
  empty: string;
  items: Conversation[];
  onOpen: (id: string) => void;
}) {
  return (
    <SectionCard title={title}>
      {items.length === 0 ? (
        <p className="text-[15px] text-slate-600">{empty}</p>
      ) : (
        <ul className="divide-y divide-slate-200">
          {items.map((t) => (
            <li
              key={t.id}
              className="grid items-center gap-x-6 gap-y-2 py-4 first:pt-0 last:pb-0 md:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)_minmax(0,1.5fr)_auto]"
            >
              <div className="min-w-0">
                <p className="text-[16px] font-semibold text-slate-900">{t.company_name}</p>
                <div className="mt-1">
                  <StatusBadge label={STAGE[t.stage].label} tone={STAGE[t.stage].tone} />
                </div>
              </div>
              <div className="min-w-0 text-[14.5px]">
                <p className="font-medium text-slate-900">{t.prospect_name}</p>
                <p className="break-all text-slate-600">{t.prospect_email}</p>
              </div>
              <div className="min-w-0 text-[14.5px]">
                <p className="text-slate-900">{happening(t)}</p>
                <p className="text-slate-600">Updated {when(t.updated_at)}</p>
              </div>
              <Button variant="outline" size="sm" onClick={() => onOpen(t.id)}>
                Open
              </Button>
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}

function ConversationRow({
  t,
  active,
  onClick,
}: {
  t: Conversation;
  active: boolean;
  onClick: () => void;
}) {
  const s = STAGE[t.stage];
  return (
    <li>
      <button
        onClick={onClick}
        className={cn(
          "w-full rounded-lg px-3 py-2.5 text-left transition-colors",
          active ? "bg-indigo-500/[0.08]" : "hover:bg-black/[0.03]",
        )}
      >
        <span className="block text-[16px] font-semibold text-slate-900">{t.company_name}</span>
        <span className="mt-0.5 mb-2 block truncate text-[14px] text-slate-600">
          {t.meeting_start ? `Meeting ${when(t.meeting_start)}` : t.prospect_name}
        </span>
        <StatusBadge label={s.label} tone={s.tone} />
      </button>
    </li>
  );
}

function ConversationDetailCard({ id, onChanged }: { id: string; onChanged: () => void }) {
  const state = useApi(`agent-conversation:${id}`, (s) => api.conversation(id, s));
  const [busy, setBusy] = useState(false);

  if (state.status === "loading") return <LoadingState />;
  if (state.status === "error") return <ErrorState error={state.error} onRetry={state.reload} />;
  const t = state.data;
  const active = ACTIVE.includes(t.stage);

  const takeOver = async () => {
    setBusy(true);
    try {
      await api.takeOverConversation(t.id);
      toast.success("The agent stopped. This conversation is yours.");
      onChanged();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not take over.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <SectionCard
      title={
        <span className="block">
          {t.company_name}
          <span className="mt-1 block text-[15px] font-normal break-all text-slate-600">
            {t.prospect_name} · {t.prospect_email}
          </span>
        </span>
      }
      description={
        <span className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-2 text-[14.5px] text-slate-700">
          <StatusBadge label={STAGE[t.stage].label} tone={STAGE[t.stage].tone} />
          {t.pipeline_stage && <span>CRM: {CRM[t.pipeline_stage]}</span>}
          {t.zoho_status && (
            <span title={t.zoho_error ?? undefined}>
              Zoho:{" "}
              {t.zoho_status === "synced"
                ? "up to date"
                : t.zoho_status === "failed"
                  ? "rejected"
                  : "waiting"}
            </span>
          )}
          {t.waiting_until && active && <span>{waitingText(t.waiting_until)}</span>}
        </span>
      }
      action={
        active && (
          <Button
            variant="outline"
            size="sm"
            onClick={takeOver}
            disabled={busy}
            className="gap-1.5"
          >
            <Hand className="size-3.5" /> Take over
          </Button>
        )
      }
    >
      <div className="space-y-8">
        {t.stage === "booked" && t.meeting_start ? (
          <MeetingBanner t={t} start={t.meeting_start} />
        ) : (
          t.outcome_note &&
          !active && (
            <div
              className={cn(
                "rounded-2xl px-5 py-4 text-[16px] text-slate-900",
                t.stage === "handed_off" ? "bg-amber-500/[0.12]" : "bg-slate-100",
              )}
            >
              {t.stage === "handed_off" && (
                <p className="mb-0.5 font-semibold">Reply to this one yourself</p>
              )}
              <p>{plain(t.outcome_note)}</p>
            </div>
          )
        )}
        <StateObject st={t.state} meetingStart={t.meeting_start} />
        <Emails events={t.events} prospect={t.prospect_name} />
      </div>
    </SectionCard>
  );
}

// ---------------------------------------------------------------------------- the meeting, the state object, the tools

const HEADING = "text-[17px] font-semibold text-slate-900";

function MeetingBanner({ t, start }: { t: ConversationDetail; start: string }) {
  const minutes = t.state.times_proposed.find((o) => sameTime(o.start, start))?.minutes;
  return (
    <div className="flex flex-wrap items-center gap-4 rounded-2xl border border-emerald-600/20 bg-emerald-50 p-5">
      <span className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-emerald-600 text-white">
        <CalendarCheck className="size-6" />
      </span>
      <div className="min-w-[200px] flex-1">
        <p className="text-[14px] font-medium text-emerald-800">Meeting booked</p>
        <p className="text-[21px] leading-snug font-semibold text-slate-900">
          {day(start)}, {time(start)}
          {minutes && ` – ${time(start, minutes)}`} IST
        </p>
      </div>
      {t.state.join_link && (
        <Button asChild className="w-full gap-2 sm:w-auto">
          <a href={t.state.join_link} target="_blank" rel="noreferrer">
            <Video className="size-4" /> Join meeting
          </a>
        </Button>
      )}
    </div>
  );
}

/** One thing the agent has learned. Nothing is drawn until it is known. */
function Field({ label, value, filled }: { label: string; value: string; filled: boolean }) {
  if (!filled) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-3.5 sm:p-4">
      <dt className="text-[14px] text-slate-600">{label}</dt>
      <dd className="mt-1 text-[17px] font-semibold text-slate-900">{value}</dd>
    </div>
  );
}

/** One offered time as a calendar leaf; the one the prospect picked is solid green. */
function SlotCard({ o, picked }: { o: OfferedSlot; picked: boolean }) {
  return (
    <li
      className={cn(
        "overflow-hidden rounded-2xl border",
        picked
          ? "border-emerald-700 bg-emerald-700 text-white shadow-lg shadow-emerald-700/25"
          : "border-slate-200 bg-white text-slate-900 shadow-sm",
      )}
    >
      <div className="flex items-center gap-2.5 p-3 2xl:gap-3.5 2xl:p-4">
        <div className="w-12 shrink-0 overflow-hidden rounded-xl bg-white text-center shadow-sm ring-1 ring-black/10">
          <p
            className={cn(
              "py-0.5 text-[12px] font-semibold text-white",
              picked ? "bg-emerald-900" : "bg-indigo-600",
            )}
          >
            {part(o.start, { month: "short" })}
          </p>
          <p className="py-1 text-[22px] leading-tight font-bold text-slate-900 tabular-nums">
            {part(o.start, { day: "numeric" })}
          </p>
        </div>
        <div className="min-w-0">
          <p className={cn("text-[14px]", picked ? "text-emerald-50" : "text-slate-600")}>
            {part(o.start, { weekday: "long" })}
          </p>
          <p className="text-[18px] leading-snug font-bold whitespace-nowrap 2xl:text-[20px] tabular-nums">
            {time(o.start)}
          </p>
          <p
            className={cn(
              "text-[14px] whitespace-nowrap",
              picked ? "text-emerald-50" : "text-slate-600",
            )}
          >
            to {time(o.start, o.minutes)}
          </p>
        </div>
      </div>
      <div
        className={cn(
          "flex min-h-10 items-center justify-between border-t px-3 py-2 2xl:px-4 text-[14px] font-medium",
          picked ? "border-white/20 bg-emerald-800" : "border-slate-100 bg-slate-50 text-slate-700",
        )}
      >
        <span>Option {o.label}</span>
        {picked ? (
          <span className="flex items-center gap-1.5 font-semibold">
            <CircleCheck className="size-4" /> Booked
          </span>
        ) : (
          <span className="font-normal text-slate-600">{o.minutes} min</span>
        )}
      </div>
    </li>
  );
}

/** The agent's memory: what it has learned so far, and the times it offered. */
function StateObject({ st, meetingStart }: { st: AgentState; meetingStart: string | null }) {
  const failures = Object.entries(st.failures ?? {}).filter(([, n]) => n > 0);
  return (
    <section>
      <h3 className={HEADING}>What the agent knows so far</h3>
      <dl className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Field
          label="Their reply"
          value={words(st.reply_status)}
          filled={st.reply_status !== "no_reply"}
        />
        <Field
          label="Calendar checked"
          value={st.calendar_checked ? "Yes" : "No"}
          filled={st.calendar_checked}
        />
        <Field
          label="Meeting"
          value={words(st.meeting_status)}
          filled={st.meeting_status !== "unscheduled"}
        />
        <Field label="CRM updated" value={st.crm_logged ? "Yes" : "No"} filled={st.crm_logged} />
        <Field
          label="Counter-offers"
          value={st.reply_round ? String(st.reply_round) : "None"}
          filled={st.reply_round > 0}
        />
        <Field
          label="Time they asked for"
          value={st.requested_time ? when(st.requested_time) : "None"}
          filled={!!st.requested_time}
        />
      </dl>

      {st.times_proposed.length > 0 && (
        <>
          <h4 className={cn(HEADING, "mt-7")}>Times offered</h4>
          <ul className="mt-3 grid gap-3 md:grid-cols-3">
            {st.times_proposed.map((o) => (
              <SlotCard key={o.start} o={o} picked={sameTime(o.start, meetingStart)} />
            ))}
          </ul>
        </>
      )}

      {(st.times_rejected.length > 0 || st.pending || failures.length > 0) && (
        <p className="mt-3 text-[14px] text-slate-600">
          {st.times_rejected.length > 0 &&
            `${st.times_rejected.length} time(s) turned down, never offered again. `}
          {st.pending && `Waiting to retry ${st.pending.tool.replaceAll("_", " ")}. `}
          {failures.map(([tool, n]) => `${words(tool)}: ${n} failure(s). `)}
        </p>
      )}
    </section>
  );
}

/** The emails of this conversation, oldest first: ours on the right, theirs on the left. */
function Emails({ events, prospect }: { events: ThreadEvent[]; prospect: string }) {
  const emails = events.flatMap((e) => {
    const { body, subject } = e.details;
    if ((e.kind !== "email_out" && e.kind !== "email_in") || typeof body !== "string") return [];
    return [
      {
        id: e.id,
        ours: e.kind === "email_out",
        at: e.created_at,
        body: body.trim(),
        subject: typeof subject === "string" ? subject : null,
      },
    ];
  });
  if (emails.length === 0) return null;
  return (
    <section className="border-t border-slate-200 pt-6">
      <h3 className={HEADING}>Emails</h3>
      <ol className="mt-4 space-y-4">
        {emails.map((m) => (
          <li
            key={m.id}
            className={cn(
              "max-w-[92%] rounded-2xl px-5 py-4 sm:max-w-[80%]",
              m.ours ? "ml-auto bg-blue-500/[0.08]" : "mr-auto bg-slate-100",
            )}
          >
            <div className="flex flex-wrap items-baseline justify-between gap-x-4">
              <p className="text-[15px] font-semibold text-slate-900">
                {m.ours ? "You" : prospect}
              </p>
              <time dateTime={m.at} className="text-[13px] text-slate-600">
                {when(m.at)}
              </time>
            </div>
            {m.subject && <p className="mt-0.5 text-[14px] text-slate-600">{m.subject}</p>}
            <p className="mt-2 text-[15px] leading-relaxed break-words whitespace-pre-wrap text-slate-900">
              {m.body}
            </p>
          </li>
        ))}
      </ol>
    </section>
  );
}
