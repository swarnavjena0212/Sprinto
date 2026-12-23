"use client";

import { useEffect, useState } from "react";
import { Maximize, Minimize, Timer } from "lucide-react";
import { BrandMark } from "@/components/layout/sidebar-nav";
import type { ConversationDetail, RunStep } from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { Celebrate } from "./celebrate";
import { ChatBox } from "./chat-box";
import { CompaniesBox } from "./companies-box";
import { CostBox } from "./cost-box";
import { estimatedCalls } from "./costs";
import { CountUp } from "./count-up";
import { DisagreementBox } from "./disagreement-box";
import { Flow, type FlowCounts } from "./flow";
import { LogBox } from "./log-box";
import { MeetingsBox } from "./meetings-box";
import { ReadingBox } from "./reading-box";
import { ReviewBox } from "./review-box";
import { actionLog, bubbles, readings, replySeconds } from "./story";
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
  const { data, online, refresh } = useWall();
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
            ? `${waiting.length} email${waiting.length === 1 ? "" : "s"} to review`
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

        <div className="wall-top">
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
          <ReplyTime seconds={replySeconds(threads)} />
          <CostBox calls={calls} ready={data.costReady} />
        </div>

        {/* One big thing on each tile. The rest opens with a click. */}
        <div className="wall-grid">
          <CompaniesBox run={run} fits={data.fits} />
          <ReviewBox run={run} onChange={refresh} />
          <ChatBox items={bubbles(threads)} count={conversations?.items.length} />
          <ReadingBox latest={readings(threads)[0]} />
          <MeetingsBox items={meetings?.items} threads={threads} />
          <DisagreementBox run={run} />
          <LogBox log={actionLog(run, drafts, threads)} />
        </div>
      </div>
    </div>
  );
}

const duration = (s: number) => (s < 90 ? `${Math.round(s)} s` : `${Math.round(s / 6) / 10} min`);

/** How fast the agent acts on a reply. */
function ReplyTime({ seconds }: { seconds: number | undefined }) {
  return (
    <section
      aria-label="Reply time"
      className="wall-box flex flex-col items-center justify-center p-4 text-center"
      style={{ "--tint": "#1e9ad6" } as React.CSSProperties}
    >
      <span className="glyph glyph-cyan flex size-12 items-center justify-center rounded-full">
        <Timer aria-hidden className="size-6" />
      </span>
      <p className="mt-2.5 text-[34px] leading-none font-semibold tracking-[-0.03em] text-slate-900 tabular-nums">
        {seconds !== undefined && "≈ "}
        <CountUp value={seconds} format={duration} />
      </p>
      <h2 className="mt-1.5 text-[17px] leading-tight font-semibold text-slate-900">Reply time</h2>
    </section>
  );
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
        void (
          full ? document.exitFullscreen() : document.documentElement.requestFullscreen()
        ).catch(() => undefined)
      }
      className="ml-auto flex size-11 items-center justify-center rounded-full bg-white text-slate-900 shadow-[var(--shadow-card)] transition-transform hover:bg-slate-100 active:scale-95"
    >
      {full ? <Minimize className="size-5" /> : <Maximize className="size-5" />}
    </button>
  );
}
