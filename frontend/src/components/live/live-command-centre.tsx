"use client";

import Link from "next/link";
import { Building, CalendarCheck, MailCheck, MessagesSquare, Radar } from "lucide-react";
import { useGreeting } from "@/components/dashboard/welcome-section";
import {
  MeetingsBoard,
  MeetingsStatusBadge,
  useMeetings,
} from "@/components/meetings/meetings-board";
import { SectionCard } from "@/components/shared/section-card";
import { StatTile, type StatTone } from "@/components/shared/stat-tile";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api/endpoints";
import { useApi, type ApiState } from "@/lib/api/use-api";
import { RunPanel, useRun } from "./run-panel";
import { TodoList } from "./todo-list";

/** One number of the pipeline; the whole tile opens the page it counts. */
function CountTile<T>({
  label,
  icon,
  tone,
  href,
  state,
  value,
}: {
  label: string;
  icon: typeof Building;
  tone: StatTone;
  href: string;
  state: ApiState<T>;
  value: (data: T) => number;
}) {
  return (
    <Link href={href} className="block rounded-[24px]">
      <StatTile
        label={label}
        icon={icon}
        tone={tone}
        value={
          state.status === "success" ? value(state.data) : state.status === "loading" ? "…" : "—"
        }
      />
    </Link>
  );
}

export function LiveCommandCentre() {
  const companies = useApi("count:all", (s) => api.listCompanies({ page: 1, pageSize: 1 }, s));
  const outreach = useApi("outreach-overview", (s) => api.outreachOverview(s));
  const conversations = useApi("agent-conversations", (s) => api.conversations(s));
  const meetings = useMeetings();
  const greeting = useGreeting();
  const run = useRun();

  return (
    <div className="space-y-6">
      <section className="hero-panel px-6 pt-8 pb-7 sm:px-10 sm:pt-10 sm:pb-9">
        <div className="relative flex flex-col gap-6 sm:flex-row sm:items-center sm:justify-between">
          <div className="max-w-2xl">
            <h1 className="text-[36px] leading-[1.08] font-semibold text-slate-900 sm:text-[46px]">
              {greeting.hello}
            </h1>
            <p className="mt-3 text-[17px] leading-relaxed text-slate-700">
              Find companies that need Sprinto, email the right person, and get a meeting booked.
            </p>
          </div>
          {run.data && run.data.status !== "running" && (
            <Button
              size="lg"
              variant="outline"
              className="shrink-0 bg-white"
              onClick={run.start}
              disabled={run.busy}
            >
              <Radar /> Find more companies
            </Button>
          )}
        </div>
      </section>

      <RunPanel run={run} />

      {run.data !== undefined && (
        <TodoList
          meetings={meetings.data}
          shownDrafts={[...(run.data?.top ?? []), ...(run.data?.earlier ?? [])].flatMap(
            (t) => t.draft_id ?? [],
          )}
        />
      )}

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        <CountTile
          label="Companies"
          icon={Building}
          tone="blue"
          href="/qualification"
          state={companies}
          value={(d) => d.total}
        />
        <CountTile
          label="Emails sent"
          icon={MailCheck}
          tone="red"
          href="/outreach"
          state={outreach}
          value={(d) => d.counts.sent}
        />
        <CountTile
          label="Conversations"
          icon={MessagesSquare}
          tone="gray"
          href="/conversations"
          state={conversations}
          value={(d) => d.items.length}
        />
        <CountTile
          label="Meetings"
          icon={CalendarCheck}
          tone="purple"
          href="/meetings"
          state={meetings.list}
          value={(d) => d.items.length}
        />
      </div>

      <SectionCard
        title={<>Meetings {meetings.data && <MeetingsStatusBadge items={meetings.data.items} />}</>}
        action={
          <Button asChild variant="outline" size="sm">
            <Link href="/meetings">See all</Link>
          </Button>
        }
      >
        <MeetingsBoard state={meetings} limit={3} />
      </SectionCard>
    </div>
  );
}
