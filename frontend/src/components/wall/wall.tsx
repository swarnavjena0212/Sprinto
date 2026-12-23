"use client";

import { useEffect, useState } from "react";
import { Maximize, Minimize } from "lucide-react";
import { BrandMark } from "@/components/layout/sidebar-nav";
import type { ConversationDetail, RunStep } from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { EmailBox, MeetingBox } from "./boxes";
import { Celebrate } from "./celebrate";
import { CostBox } from "./cost-box";
import { estimatedCalls } from "./costs";
import { Flow, type FlowCounts } from "./flow";
import { Galaxy } from "./galaxy";
import { useWall } from "./use-wall";

const STEP: Record<RunStep, { at: keyof FlowCounts; text: string }> = {
  find: { at: "found", text: "Finding companies" },
  research: { at: "found", text: "Reading websites" },
  fit: { at: "checked", text: "Checking the fit" },
  contacts: { at: "people", text: "Finding the right person" },
  drafts: { at: "written", text: "Writing emails" },
  review: { at: "written", text: "Finishing up" },
};

const hasReply = (t: ConversationDetail) => t.events.some((e) => e.kind === "email_in");

export function Wall() {
  const { data, online } = useWall();
  const now = useNow();
  const { run, fit, drafts, conversations, meetings, threads } = data;

  const running = run?.status === "running";
  const waiting = drafts?.items.filter((d) => !["sent", "rejected", "failed"].includes(d.status));
  // Until its conversation is read, a reply is not known: show the number only when all are.
  const replied =
    conversations && threads.length >= Math.min(conversations.items.length, 20)
      ? threads.filter(hasReply).length
      : undefined;
  const sent = drafts?.counts.sent;
  const booked = meetings?.items.filter((m) => m.status === "scheduled").length;
  const cancelled = meetings?.items.filter((m) => m.status === "cancelled").length;
  const checked = fit?.filter((q) => q.assessment).length;
  const calls = [...data.calls, ...estimatedCalls(run, threads)];

  const status =
    online === null
      ? "Connecting"
      : !online
        ? "Reconnecting"
        : running
          ? STEP[run.step].text
          : waiting?.length
            ? `${waiting.length} email${waiting.length === 1 ? "" : "s"} waiting for a yes`
            : conversations?.items.some((c) =>
                  ["awaiting_reply", "times_offered"].includes(c.stage),
                )
              ? "Watching for replies"
              : "Ready";

  return (
    <div className="wall">
      <Celebrate now={{ sent, replied, booked, cancelled }} />
      <div className="wall-fit relative mx-auto flex flex-col gap-3.5 p-4 lg:p-5">
        <header className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <div className="flex items-center gap-3">
            <BrandMark />
            <h1 className="text-[26px] font-semibold">
              <span className="text-gradient">Live dashboard</span>
            </h1>
          </div>
          <p
            role="status"
            className="flex items-center gap-2.5 rounded-full bg-white px-4 py-2 text-[15px] font-medium text-slate-900 shadow-[var(--shadow-card)]"
          >
            <span
              aria-hidden
              className={cn("wall-dot", online === false ? "bg-rose-500" : "bg-emerald-500")}
            />
            {status}
          </p>
          <FullScreenButton />
        </header>

        <Flow
          busy={running}
          active={running ? STEP[run.step].at : null}
          counts={{
            found: data.companies,
            checked,
            people: data.contacts?.companies_with_contacts,
            written: drafts?.total,
            sent,
            replied,
            booked,
          }}
        />

        <div className="wall-grid">
          <Galaxy run={run} />
          <EmailBox drafts={drafts} waiting={waiting?.length ?? 0} />
          <MeetingBox items={meetings?.items} now={now} />
          <CostBox calls={calls} ready={data.costReady} companies={checked ?? 0} />
        </div>
      </div>
    </div>
  );
}

/** Empty until the browser is running, so the server never prints a date. */
function useNow() {
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => {
    const tick = () => setNow(new Date());
    const first = setTimeout(tick, 0);
    const timer = setInterval(tick, 60_000);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, []);
  return now;
}

function FullScreenButton() {
  const [full, setFull] = useState(false);
  useEffect(() => {
    const update = () => setFull(document.fullscreenElement !== null);
    document.addEventListener("fullscreenchange", update);
    return () => document.removeEventListener("fullscreenchange", update);
  }, []);
  const label = full ? "Leave full screen" : "Full screen";
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={() =>
        void (full
          ? document.exitFullscreen()
          : document.documentElement.requestFullscreen()
        ).catch(() => undefined)
      }
      className="ml-auto flex size-11 items-center justify-center rounded-full bg-white text-slate-900 shadow-[var(--shadow-card)] transition-transform hover:bg-slate-100 active:scale-95"
    >
      {full ? <Minimize className="size-5" /> : <Maximize className="size-5" />}
    </button>
  );
}
