import { CalendarCheck, CalendarX, MailCheck } from "lucide-react";
import type { ConversationDetail, Meeting } from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { Big, Waiting } from "./bits";
import { Box } from "./box-title";
import { CountUp } from "./count-up";
import { clock, dayName, dayNumber, inviteSent, monthName } from "./story";

/** Who, when in Indian time, and whether the invite went out. */
export function MeetingsBox({
  items,
  threads,
}: {
  items: Meeting[] | undefined;
  threads: ConversationDetail[];
}) {
  const list = [...(items ?? [])].sort(
    (a, b) =>
      Number(a.status === "cancelled") - Number(b.status === "cancelled") ||
      a.current_start.localeCompare(b.current_start),
  );
  const next = list.find((m) => m.status !== "cancelled");
  const cancelled = list.filter((m) => m.status === "cancelled").length;
  return (
    <Box
      title="Meetings"
      icon={CalendarCheck}
      glyph="glyph-green"
      tint="#24a548"
      face={
        next ? (
          <div key={next.current_start} className="wall-pop flex flex-col items-center">
            <Leaf m={next} big />
            <p className="mt-3 text-[20px] font-semibold tracking-[-0.02em] text-slate-900">
              {clock(next.current_start)} IST
            </p>
          </div>
        ) : (
          <Big>
            <CountUp value={items ? 0 : undefined} />
          </Big>
        )
      }
      aside={
        <span className="flex items-center gap-1.5 text-[13px] font-medium text-slate-600">
          <CalendarX aria-hidden className="size-4" /> {items ? cancelled : "–"} cancelled
        </span>
      }
    >
      {list.length === 0 ? (
        <Waiting icon={CalendarCheck}>Booked meetings appear here</Waiting>
      ) : (
        <ul tabIndex={0} className="wall-scroll flex flex-1 flex-col gap-5">
          {list.map((m) => {
            const off = m.status === "cancelled";
            return (
              <li key={`${m.id}:${m.current_start}`} className="wall-pop flex items-center gap-3">
                <Leaf m={m} />
                <div className="min-w-0 flex-1">
                  <p
                    className={cn(
                      "truncate text-[16px] font-semibold text-slate-900",
                      off && "line-through",
                    )}
                  >
                    {m.person_name}
                    {m.company_name && (
                      <span className="font-normal text-slate-600"> · {m.company_name}</span>
                    )}
                  </p>
                  <p className="text-[14.5px] text-slate-800">
                    {dayName(m.current_start)}, {clock(m.current_start)} IST
                  </p>
                  <p className="flex gap-2 text-[13px] font-semibold">
                    {off ? (
                      <span className="text-rose-700">Cancelled</span>
                    ) : (
                      inviteSent(m, threads) && (
                        <span className="flex items-center gap-1 text-emerald-700">
                          <MailCheck aria-hidden className="size-3.5" /> Invite sent
                        </span>
                      )
                    )}
                    {m.rescheduled && !off && <span className="text-amber-800">Moved</span>}
                  </p>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Box>
  );
}

/** A page of a wall calendar. */
function Leaf({ m, big }: { m: Meeting; big?: boolean }) {
  return (
    <span
      className={cn(
        "shrink-0 overflow-hidden bg-white text-center shadow-[var(--shadow-card)] ring-1 ring-black/5",
        big ? "w-[104px] rounded-[22px]" : "w-[58px] rounded-[14px]",
      )}
    >
      <span
        className={cn(
          "block font-semibold text-white",
          big ? "py-1 text-[16px]" : "py-0.5 text-[12px]",
          m.status === "cancelled" ? "bg-slate-500" : "bg-[#d92d20]",
        )}
      >
        {monthName(m.current_start)}
      </span>
      <span
        className={cn(
          "block leading-none font-bold text-slate-900 tabular-nums",
          big ? "py-2.5 text-[50px]" : "py-1.5 text-[24px]",
        )}
      >
        {dayNumber(m.current_start)}
      </span>
    </span>
  );
}
