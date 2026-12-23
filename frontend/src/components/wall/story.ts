import type {
  ConversationDetail,
  DraftQueue,
  Meeting,
  PipelineRun,
  ThreadEvent,
} from "@/lib/api/types";
import { plain } from "@/lib/plain";

/** What the saved events mean, in plain words. Everything here is worked out; nothing is made up. */

const ZONE = "Asia/Kolkata";
const format = (options: Intl.DateTimeFormatOptions) => {
  const f = new Intl.DateTimeFormat("en-IN", { ...options, timeZone: ZONE });
  return (iso: string) => f.format(new Date(iso));
};
export const clock = format({ hour: "numeric", minute: "2-digit" });
export const dayName = format({ weekday: "long" });
export const dayNumber = format({ day: "numeric" });
export const monthName = format({ month: "short" });

const text = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : null);

interface Turn {
  reply: ThreadEvent;
  after: ThreadEvent[];
}

/** One turn: a reply from them, and everything the agent did because of it. */
function turnsOf(t: ConversationDetail): Turn[] {
  const turns: Turn[] = [];
  for (const e of [...t.events].sort((a, b) => a.seq - b.seq)) {
    if (e.kind === "email_in") turns.push({ reply: e, after: [] });
    else turns.at(-1)?.after.push(e);
  }
  return turns;
}

const isRead = (e: ThreadEvent) => e.kind === "classified" && !e.details.resumed;
const isAnswer = (e: ThreadEvent) => e.kind === "email_out" || isBooking(e);
const result = (e: ThreadEvent) => (e.details.result ?? {}) as { status?: string; invite?: string };
const isBooking = (e: ThreadEvent) => e.kind === "meeting_booked" && result(e).status === "booked";

/** The step where the agent decided to send nothing back, if it did. */
function silentStep({ reply, after }: Turn): ThreadEvent | undefined {
  if (after.some(isAnswer)) return undefined;
  if (after.length === 0)
    return reply.summary.includes("after the conversation ended") ? reply : undefined;
  return after.findLast(
    (e) =>
      e.kind === "ended" || e.kind === "handed_off" || (isRead(e) && e.details.tool === "done"),
  );
}

// ---------------------------------------------------------------- the agent's reading

export const LABELS: Record<string, { label: string; from: string; to: string }> = {
  interested: { label: "Interested", from: "#34c759", to: "#147a33" },
  counter_proposed: { label: "Wants another time", from: "#ff9f0a", to: "#b34f00" },
  needs_info: { label: "Has a question", from: "#32ade6", to: "#0058b8" },
  mixed: { label: "Maybe later", from: "#a78bfa", to: "#5a3fe0" },
  not_interested: { label: "Not interested", from: "#ff6f66", to: "#b81f17" },
  unclear: { label: "Not clear", from: "#8e8e93", to: "#4b4b50" },
};

export interface Reading {
  id: string;
  company: string;
  at: string;
  status: string;
  reason: string | null;
  quote: string | null;
}

export function readings(threads: ConversationDetail[]): Reading[] {
  return threads
    .flatMap((t) =>
      turnsOf(t).flatMap(({ after }) => {
        const read = after.filter(isRead);
        const first = read[0];
        const status = text(first?.details.reply_status);
        if (!first || !status || !(status in LABELS)) return [];
        return [
          {
            id: first.id,
            company: t.company_name,
            at: first.created_at,
            status,
            reason: text(first.details.reason),
            quote: read.map((e) => text(e.details.quote)).find((q) => q !== null) ?? null,
          },
        ];
      }),
    )
    .sort((a, b) => b.at.localeCompare(a.at));
}

// ---------------------------------------------------------------- the emails

export interface Bubble {
  id: string;
  ours: boolean;
  company: string;
  at: string;
  body: string;
}

export function bubbles(threads: ConversationDetail[]): Bubble[] {
  return threads
    .flatMap((t) =>
      t.events.flatMap((e) => {
        const body = text(e.details.body);
        if ((e.kind !== "email_out" && e.kind !== "email_in") || !body) return [];
        const at = text(e.details.received_at) ?? e.created_at;
        return [
          { id: e.id, seq: e.seq, ours: e.kind === "email_out", company: t.company_name, at, body },
        ];
      }),
    )
    .sort((a, b) => a.seq - b.seq);
}

// ---------------------------------------------------------------- the action log

export type LogKind =
  "find" | "write" | "send" | "reply" | "read" | "meet" | "silent" | "note" | "problem";

export interface LogEntry {
  id: string;
  at: string;
  seq: number;
  kind: LogKind;
  text: string;
  about: string | null;
}

function toEntry(e: ThreadEvent): { kind: LogKind; text: string } {
  switch (e.kind) {
    case "email_out": {
      const what = /^Sent the (.+) to \S+$/.exec(e.summary)?.[1];
      return { kind: "send", text: what ? `Sent the ${what}` : "Sent the first email" };
    }
    case "email_in":
      return { kind: "reply", text: "Got a reply" };
    case "classified":
      return {
        kind: "read",
        text: `Read it as “${LABELS[String(e.details.reply_status)]?.label ?? "Not clear"}”`,
      };
    case "calendar_checked":
      return { kind: "meet", text: "Checked the calendar" };
    case "meeting_booked":
      return isBooking(e)
        ? { kind: "meet", text: plain(e.summary) }
        : { kind: "problem", text: "That time was taken" };
    case "crm_updated":
      return { kind: "note", text: `CRM: ${plain(String(e.details.to ?? "updated"))}` };
    case "handed_off":
      return { kind: "note", text: "Asked you to step in" };
    case "timed_out":
      return { kind: "note", text: "No reply in time" };
    case "ended":
      return { kind: "note", text: "Closed the conversation" };
    case "error":
      return { kind: "problem", text: plain(e.summary) };
  }
}

function silentReason(e: ThreadEvent, t: ConversationDetail) {
  if (e.kind === "email_in") return "the conversation was over";
  if (e.kind === "handed_off") return "this one needs you";
  return t.state.reply_status === "not_interested" ? "they said no" : "nothing to answer";
}

export function actionLog(
  run: PipelineRun | null | undefined,
  drafts: DraftQueue | undefined,
  threads: ConversationDetail[],
): LogEntry[] {
  const log: LogEntry[] = [];
  const add = (
    id: string,
    at: string,
    kind: LogKind,
    words: string,
    about: string | null,
    seq = 0,
  ) => log.push({ id, at, seq, kind, text: words, about });

  if (run) {
    add("run", run.started_at, "find", "Started looking for companies", null);
    if (run.completed_at && run.status === "ready")
      add("ready", run.completed_at, "find", `Checked ${run.checked} companies for fit`, null);
    for (const t of run.top)
      for (const h of t.history)
        if (h.kind !== "asked")
          add(
            `${t.company_id}:${h.kind}:${h.at}`,
            h.at,
            "write",
            h.kind === "edited" ? "You edited the email" : "Changed the email as you asked",
            t.name,
          );
  }
  for (const d of drafts?.items ?? [])
    add(`draft:${d.id}`, d.created_at, "write", "Wrote an email", d.company_name);

  for (const t of threads) {
    const turns = turnsOf(t);
    const firstReads = new Set(turns.map((x) => x.after.find(isRead)?.id));
    const silent = new Set(turns.flatMap((x) => silentStep(x)?.id ?? []));
    for (const e of t.events) {
      if (e.kind !== "classified" || firstReads.has(e.id)) {
        const entry = toEntry(e);
        add(e.id, e.created_at, entry.kind, entry.text, t.company_name, e.seq);
      }
      if (silent.has(e.id))
        add(
          `silent:${e.id}`,
          e.created_at,
          "silent",
          `Stayed silent: ${silentReason(e, t)}`,
          t.company_name,
          e.seq + 0.5,
        );
    }
  }
  return log.sort((a, b) => b.at.localeCompare(a.at) || b.seq - a.seq);
}

// ---------------------------------------------------------------- numbers

/** Average seconds from their email landing to the agent acting on it. */
export function replySeconds(threads: ConversationDetail[]): number | undefined {
  const all = threads.flatMap((t) =>
    turnsOf(t).flatMap(({ reply, after }) => {
      const got = text(reply.details.received_at);
      const answer = after.find(isAnswer);
      if (!got || !answer) return [];
      return [Math.max(0, (Date.parse(answer.created_at) - Date.parse(got)) / 1000)];
    }),
  );
  return all.length ? all.reduce((a, b) => a + b, 0) / all.length : undefined;
}

/** The booking step says how the invite went out. A meeting booked by hand has none. */
export function inviteSent(m: Meeting, threads: ConversationDetail[]): boolean {
  const booking = threads.find((t) => t.meeting_id === m.id)?.events.findLast(isBooking);
  return !!booking && !!result(booking).invite;
}
