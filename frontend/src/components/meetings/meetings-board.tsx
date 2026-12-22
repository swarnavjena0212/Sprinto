"use client";

import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import { ArrowRight, Check, Mail, X } from "lucide-react";
import { EmptyState, ErrorState, LoadingState } from "@/components/live/api-states";
import { StatusBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import type { Meeting, MeetingList, MeetingRequest } from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";

// ---------------------------------------------------------------------------- time helpers (IST)

const DAY = new Intl.DateTimeFormat("en-IN", {
  weekday: "short",
  day: "numeric",
  month: "short",
  timeZone: "Asia/Kolkata",
});
const CLOCK = new Intl.DateTimeFormat("en-IN", {
  hour: "numeric",
  minute: "2-digit",
  hour12: true,
  timeZone: "Asia/Kolkata",
});

const day = (iso: string) => DAY.format(new Date(iso));
const clock = (iso: string) => CLOCK.format(new Date(iso)).toUpperCase();

function shift(minutes: number) {
  const sign = minutes > 0 ? "+" : "−";
  const m = Math.abs(minutes);
  const text =
    m >= 60 && m % 60 === 0
      ? `${m / 60} h`
      : m >= 60
        ? `${Math.floor(m / 60)} h ${m % 60} min`
        : `${m} min`;
  return `${sign}${text}`;
}

// ---------------------------------------------------------------------------- data hook

/** Meetings list plus the actions that change it. All views share one copy of the data. */
export function useMeetings() {
  const [override, setOverride] = useState<MeetingList | null>(null);
  const [checking, setChecking] = useState(false);
  const list = useApi("meetings", (s) => api.meetings(s));
  const data = override ?? list.data;

  const replace = (m: Meeting) => {
    if (!data) return;
    setOverride({ ...data, items: data.items.map((x) => (x.id === m.id ? m : x)) });
  };

  const checkReplies = async () => {
    setChecking(true);
    try {
      const out = await api.checkMeetingReplies();
      setOverride(out.meetings);
      if (out.errors.length) toast.error(out.errors[0]);
      else if (out.new_requests)
        toast.success(
          `${out.new_requests} new time ${out.new_requests === 1 ? "request" : "requests"} found.`,
        );
      else
        toast.success(
          out.emails_read
            ? `Read ${out.emails_read} new ${out.emails_read === 1 ? "email" : "emails"}; none ask to move a meeting.`
            : "No new emails from your meeting contacts.",
        );
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not read replies.");
    } finally {
      setChecking(false);
    }
  };

  const decide = async (r: MeetingRequest, accept: boolean) => {
    try {
      const m = accept
        ? await api.acceptMeetingRequest(r.id)
        : await api.ignoreMeetingRequest(r.id);
      replace(m);
      toast.success(accept ? `Moved to ${clock(m.current_start)}.` : "Kept the current time.");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not save that.");
    }
  };

  const added = (m: Meeting) => {
    if (!data) return list.reload();
    const items = [...data.items, m].sort((a, b) => a.current_start.localeCompare(b.current_start));
    setOverride({ ...data, items });
  };

  const reload = () => {
    setOverride(null);
    list.reload();
  };

  return { list, data, checking, checkReplies, decide, added, reload };
}

type MeetingsState = ReturnType<typeof useMeetings>;

// ---------------------------------------------------------------------------- board

/** The meetings list: when, who, and any client request waiting. */
export function MeetingsBoard({
  state,
  limit,
}: {
  state: MeetingsState;
  limit?: number;
}) {
  const { list, data } = state;
  if (list.status === "loading" && !data) return <LoadingState label="Loading meetings…" />;
  if (list.status === "error" && !data)
    return <ErrorState error={list.error} onRetry={state.reload} />;
  if (!data) return null;

  const items = limit ? data.items.slice(0, limit) : data.items;
  if (!items.length)
    return (
      <EmptyState title="No meetings booked yet">
        The reply agent books a meeting here when a prospect confirms a time. Follow it on the{" "}
        <Link href="/conversations" className="font-medium text-indigo-600">
          Conversations
        </Link>{" "}
        page.
      </EmptyState>
    );

  return (
    <div>
      <ul className="divide-y divide-slate-200/80">
        {items.map((m) => (
          <MeetingRow key={m.id} m={m} state={state} />
        ))}
      </ul>
      {limit && data.items.length > limit && (
        <p className="pt-2 text-[14px] text-slate-600">
          Showing {limit} of {data.items.length}.{" "}
          <Link href="/meetings" className="font-medium text-indigo-600">
            See all
          </Link>
        </p>
      )}
    </div>
  );
}

/** One meeting at a glance: date, who, time, how soon. The old time shows only when it was moved. */
function MeetingRow({ m, state }: { m: Meeting; state: MeetingsState }) {
  const pending = m.requests.find((r) => r.status === "pending");
  const soon = m.status === "cancelled" ? "Cancelled" : howSoon(m.current_start);
  return (
    <li className="py-4 first:pt-1 last:pb-1">
      <div className="flex items-center gap-4">
        <DateTile iso={m.current_start} />
        <div className="flex min-w-0 flex-1 flex-col gap-1 sm:flex-row sm:items-center sm:justify-between sm:gap-6">
          <div className="min-w-0">
            <p className="text-[18px] leading-snug font-semibold break-words text-slate-900">
              {m.company_name ?? m.person_name}
            </p>
            {m.company_name && <p className="text-[14.5px] text-slate-600">{m.person_name}</p>}
          </div>
          <div className="sm:text-right">
            <p className="text-[18px] leading-snug font-semibold whitespace-nowrap text-slate-900 tabular-nums">
              {clock(m.current_start)} <span className="text-[14px] font-medium text-slate-600">IST</span>
            </p>
            <p className="text-[14.5px] text-slate-600">
              {soon} · {m.duration_minutes} min
            </p>
            {m.rescheduled && (
              <p className="text-[14px] font-medium text-indigo-700">
                Moved from {day(m.original_start)}, {clock(m.original_start)}
              </p>
            )}
          </div>
        </div>
      </div>
      {pending && (
        <div className="mt-3">
          <PendingRequest r={pending} state={state} />
        </div>
      )}
    </li>
  );
}

function DateTile({ iso }: { iso: string }) {
  const [weekday, date, month] = ["weekday", "day", "month"].map((k) =>
    new Intl.DateTimeFormat("en-IN", {
      [k]: k === "day" ? "numeric" : "short",
      timeZone: "Asia/Kolkata",
    }).format(new Date(iso)),
  );
  return (
    <div className="w-16 shrink-0 overflow-hidden rounded-xl bg-white text-center shadow-sm ring-1 ring-black/10">
      <p className="bg-indigo-600 py-0.5 text-[12.5px] font-semibold text-white">{weekday}</p>
      <p className="pt-1 text-[24px] leading-none font-bold text-slate-900 tabular-nums">{date}</p>
      <p className="pb-1.5 text-[12.5px] font-medium text-slate-600">{month}</p>
    </div>
  );
}

/** "Today", "Tomorrow", "In 3 days" by calendar day in India, or "Past" once it has started. */
function howSoon(iso: string) {
  const key = (d: Date) => Date.parse(d.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" }));
  const now = new Date();
  const start = new Date(iso);
  if (start < now) return "Past";
  const days = Math.round((key(start) - key(now)) / 86_400_000);
  return days === 0 ? "Today" : days === 1 ? "Tomorrow" : `In ${days} days`;
}

function PendingRequest({ r, state }: { r: MeetingRequest; state: MeetingsState }) {
  const [busy, setBusy] = useState(false);
  const act = async (accept: boolean) => {
    setBusy(true);
    await state.decide(r, accept);
    setBusy(false);
  };
  return (
    <div className="flex flex-col gap-3 rounded-2xl bg-amber-500/[0.09] px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <p className="text-[13px] font-semibold text-amber-900">
          <Mail className="mr-1.5 inline size-3.5 -translate-y-px" />
          {r.email_from} asks to move it{" "}
          {r.requested_delay_minutes ? shift(r.requested_delay_minutes) : ""}
          {r.proposed_start && (
            <>
              <ArrowRight className="mx-1 inline size-3 -translate-y-px" />
              <span className="whitespace-nowrap">{clock(r.proposed_start)}</span>
            </>
          )}
        </p>
        {r.email_excerpt && (
          <p className="mt-1 text-[12.5px] leading-snug text-amber-900/80 italic">
            “{r.email_excerpt}”
          </p>
        )}
        <p className="mt-1 text-[11.5px] text-amber-900/60">
          Read by {r.provider === "gemini" ? "Gemini" : r.provider} · {day(r.email_received_at)}{" "}
          {clock(r.email_received_at)}
        </p>
      </div>
      <div className="flex shrink-0 gap-2">
        <Button size="sm" disabled={busy || !r.proposed_start} onClick={() => act(true)}>
          <Check /> Accept {r.proposed_start ? clock(r.proposed_start) : ""}
        </Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => act(false)}>
          <X /> Keep time
        </Button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------- summary numbers

export function meetingCounts(items: Meeting[]) {
  const now = Date.now();
  return {
    upcoming: items.filter((m) => new Date(m.current_start).getTime() >= now).length,
    moved: items.filter((m) => m.rescheduled).length,
    waiting: items.filter((m) => m.requests.some((r) => r.status === "pending")).length,
  };
}

export function MeetingsStatusBadge({ items }: { items: Meeting[] }) {
  const { waiting } = meetingCounts(items);
  return waiting ? <StatusBadge label={`${waiting} waiting for you`} tone="warning" /> : null;
}
