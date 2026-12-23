import { CalendarCheck, CalendarClock, CalendarX, Mail, MailCheck, type LucideIcon } from "lucide-react";
import type { DraftQueue, Meeting } from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { BoxTitle } from "./box-title";
import { CountUp } from "./count-up";

const ZONE = "Asia/Kolkata";
const dayKey = (d: Date) => d.toLocaleDateString("en-CA", { timeZone: ZONE });
const MAX_ENVELOPES = 12;

/** One envelope per email: green once sent, pale while it waits. */
export function EmailBox({ drafts, waiting }: { drafts?: DraftQueue; waiting: number }) {
  const sent = drafts?.counts.sent;
  const envelopes = [
    ...Array.from({ length: sent ?? 0 }, () => true),
    ...Array.from({ length: waiting }, () => false),
  ].slice(0, MAX_ENVELOPES);
  return (
    <section aria-label="Emails" className="wall-box flex flex-col p-5">
      <BoxTitle icon={MailCheck} glyph="glyph-pink">
        Emails sent
      </BoxTitle>
      <p className="wall-big mt-3">
        <CountUp value={sent} />
      </p>
      <div aria-hidden className="my-3 flex flex-1 flex-wrap content-center gap-2.5">
        {envelopes.map((done, i) => {
          const Icon = done ? MailCheck : Mail;
          return (
            <span
              key={`${i}-${done}`}
              className={cn(
                "wall-pop flex size-14 items-center justify-center rounded-[18px]",
                done ? "glyph glyph-green" : "bg-rose-50 text-[#c42a6c]",
              )}
            >
              <Icon className="size-7" />
            </span>
          );
        })}
      </div>
      <p className="wall-note">{drafts ? `${waiting} waiting for a yes` : " "}</p>
    </section>
  );
}

const DAYS = 7;
const DAY_MS = 86_400_000;

export function MeetingBox({ items, now }: { items?: Meeting[]; now: Date | null }) {
  const booked = items?.filter((m) => m.status === "scheduled");
  const cancelled = items?.filter((m) => m.status === "cancelled");
  const moved = booked?.filter((m) => m.rescheduled);
  const busy = new Set(booked?.map((m) => dayKey(new Date(m.current_start))));
  const days = now
    ? Array.from({ length: DAYS }, (_, i) => new Date(now.getTime() + i * DAY_MS))
    : [];
  const rest: { label: string; count?: number; icon: LucideIcon }[] = [
    { label: "moved", count: moved?.length, icon: CalendarClock },
    { label: "cancelled", count: cancelled?.length, icon: CalendarX },
  ];
  return (
    <section aria-label="Meetings" className="wall-box flex flex-col p-5">
      <BoxTitle icon={CalendarCheck} glyph="glyph-indigo">
        Meetings booked
      </BoxTitle>
      <p className="wall-big mt-3">
        <CountUp value={booked?.length} />
      </p>
      <ol aria-label="Next seven days" className="my-3 grid flex-1 grid-cols-7 content-center gap-1.5">
        {days.map((d) => {
          const on = busy.has(dayKey(d));
          return (
            <li
              key={dayKey(d)}
              className={cn(
                "flex flex-col items-center rounded-2xl py-2 leading-tight",
                on ? "wall-pop glyph glyph-green" : "bg-slate-100 text-slate-600",
              )}
            >
              <span className="text-[12px]">
                {d.toLocaleDateString("en-IN", { weekday: "narrow", timeZone: ZONE })}
              </span>
              <span className="text-[17px] font-semibold tabular-nums">
                {d.toLocaleDateString("en-IN", { day: "numeric", timeZone: ZONE })}
              </span>
              {on && <span className="sr-only">has a meeting</span>}
            </li>
          );
        })}
      </ol>
      <p className="wall-note flex gap-5">
        {rest.map(({ label, count, icon: Icon }) => (
          <span key={label} className="flex items-center gap-1.5">
            <Icon aria-hidden className="size-4" />
            {count ?? "–"} {label}
          </span>
        ))}
      </p>
    </section>
  );
}
