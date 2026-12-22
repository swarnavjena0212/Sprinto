"use client";

import Link from "next/link";
import { useState } from "react";
import { CircleAlert, MailCheck, Plus, Search } from "lucide-react";
import { SectionCard } from "@/components/shared/section-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { PillTabs } from "@/components/shared/pill-tabs";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent } from "@/components/ui/tabs";
import { EmptyState, ErrorState, LoadingState } from "@/components/live/api-states";
import { api } from "@/lib/api/endpoints";
import {
  DISAGREEMENT_LEVEL_META,
  OUTREACH_STATUS_META,
  OUTREACH_STATUS_ORDER,
} from "@/lib/api/labels";
import type { OutreachStatus } from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import { cn } from "@/lib/utils";
import { ComposeSection } from "./compose-section";
import { EmailScores, WeeklyDisagreement } from "./insights-sections";
import { FeedbackLoop } from "./feedback-loop";

const ACTION_LABEL: Record<string, string> = {
  start_review: "Review",
  edit: "Review",
  approve: "Review",
  send: "Send",
  reopen: "Reopen",
  reject: "Review",
};

export function LiveOutreach() {
  const [refresh, setRefresh] = useState(0);
  const [status, setStatus] = useState<OutreachStatus | "all">("all");
  const [q, setQ] = useState("");
  const config = useApi("outreach-config", (s) => api.outreachConfig(s));
  const queue = useApi(`outreach-queue:${refresh}:${status}:${q.trim()}`, (s) =>
    api.outreachQueue({ status: status === "all" ? undefined : status, q }, s),
  );
  const eligible = useApi(`outreach-eligible`, (s) => api.outreachEligible(s));
  const insights = useApi(`outreach-insights:${refresh}`, (s) => api.outreachInsights(s));
  const learnings = useApi(`outreach-learnings:${refresh}`, (s) => api.outreachLearnings(s));
  const bump = () => setRefresh((n) => n + 1);

  return (
    <div className="space-y-6">
      <div className="hero-panel flex flex-col gap-5 px-6 py-7 sm:flex-row sm:items-end sm:justify-between sm:px-9 sm:py-9">
        <div className="relative">
          <p className="mb-3 flex items-center gap-2 text-[13px] font-medium text-slate-600">
            <span className="glyph glyph-pink flex size-7 items-center justify-center rounded-[8px]">
              <MailCheck className="size-[15px]" strokeWidth={2.2} />
            </span>
            Emails
          </p>
          <h1 className="text-[36px] leading-[1.08] font-semibold tracking-[-0.028em] text-slate-900 sm:text-[46px]">
            Write and <span className="text-gradient">send</span>
          </h1>
          <p className="mt-3 max-w-3xl text-[16px] leading-relaxed text-slate-600">
            The AI writes a first draft. You edit it and send it.{" "}
            {config.data?.sending.mode === "prospect"
              ? ""
              : "Test mode: emails go only to you, never to the company."}
          </p>
        </div>
        <Button asChild size="lg" className="relative shrink-0">
          <Link href="/discovery">
            <Plus /> Find companies
          </Link>
        </Button>
      </div>

      {config.status === "success" &&
        (!config.data.ai_configured || !config.data.sending.configured) && (
          <div className="grid gap-3 md:grid-cols-2">
            {!config.data.ai_configured && (
              <SetupNote title="Drafting needs Gemini">
                Add a Gemini API key in the backend settings and restart the backend. Without it, no
                drafts are written and nothing is scored — none are faked.
              </SetupNote>
            )}
            {!config.data.sending.configured && (
              <SetupNote title="Sending is not set up">
                {config.data.sending.reason} You can still draft, edit and reject.
              </SetupNote>
            )}
          </div>
        )}

      <Tabs defaultValue="write" className="gap-5">
        <PillTabs
          items={[
            { value: "write", label: "Write" },
            {
              value: "all",
              label: "All emails",
              count: Object.values(queue.data?.counts ?? {}).reduce((a, b) => a + b, 0),
            },
            { value: "scores", label: "Scores and learning" },
          ]}
        />
        <TabsContent value="write" forceMount className="min-w-0 data-[state=inactive]:hidden">
          {eligible.status === "loading" || config.status === "loading" ? (
            <LoadingState />
          ) : eligible.status === "error" ? (
            <ErrorState error={eligible.error} onRetry={eligible.reload} />
          ) : config.status === "error" ? (
            <ErrorState error={config.error} onRetry={config.reload} />
          ) : (
            <ComposeSection eligible={eligible.data} config={config.data} onChanged={bump} />
          )}
        </TabsContent>
        <TabsContent value="scores" className="min-w-0 space-y-6">
          {insights.status === "success" && (
            <>
              <WeeklyDisagreement data={insights.data} />
              <EmailScores data={insights.data} />
            </>
          )}
          {insights.status === "error" && (
            <ErrorState error={insights.error} onRetry={insights.reload} />
          )}

          {learnings.status === "success" && <FeedbackLoop data={learnings.data} />}
          {learnings.status === "error" && (
            <ErrorState error={learnings.error} onRetry={learnings.reload} />
          )}
        </TabsContent>
        <TabsContent value="all" className="min-w-0">
          <SectionCard className="min-w-0" title="All emails">
            <div className="space-y-4">
              <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
                <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by status">
                  {(["all", ...OUTREACH_STATUS_ORDER] as const)
                    .filter((s) => s === "all" || s === status || queue.data?.counts[s])
                    .map((s) => {
                      const count =
                        s === "all"
                          ? Object.values(queue.data?.counts ?? {}).reduce((a, b) => a + b, 0)
                          : queue.data?.counts[s];
                      return (
                        <button
                          key={s}
                          type="button"
                          onClick={() => setStatus(s)}
                          aria-pressed={status === s}
                          className={cn(
                            "pressable rounded-full px-3 py-1 text-[13px] font-medium transition-colors",
                            status === s
                              ? "bg-slate-900 text-white"
                              : "bg-black/[0.05] text-slate-600 hover:bg-black/[0.08]",
                          )}
                        >
                          {s === "all" ? "All" : OUTREACH_STATUS_META[s].label}
                          {count !== undefined && (
                            <span className="ml-1.5 tabular-nums opacity-60">{count}</span>
                          )}
                        </button>
                      );
                    })}
                </div>
                <label className="relative block lg:w-72">
                  <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-400" />
                  <span className="sr-only">Search company or contact</span>
                  <input
                    value={q}
                    onChange={(e) => setQ(e.target.value)}
                    placeholder="Search company or contact"
                    className="h-9 w-full rounded-full bg-black/[0.05] pr-3 pl-9 text-[14px] outline-none placeholder:text-slate-400 focus:bg-white focus:ring-4 focus:ring-indigo-600/20"
                  />
                </label>
              </div>

              {queue.status === "loading" && <LoadingState />}
              {queue.status === "error" && (
                <ErrorState error={queue.error} onRetry={queue.reload} />
              )}
              {queue.status === "success" &&
                (queue.data.items.length === 0 ? (
                  <EmptyState
                    title={
                      status === "all" && !q.trim()
                        ? "No drafts yet"
                        : "No drafts match these filters"
                    }
                  >
                    {status === "all" && !q.trim()
                      ? "Open the Write tab to create the first one."
                      : "Try another status or search."}
                  </EmptyState>
                ) : (
                  <div className="-mx-2 overflow-x-auto">
                    <table className="w-full min-w-[720px] text-[14.5px]">
                      <thead>
                        <tr className="text-left text-[13px] font-medium text-slate-600">
                          <th className="px-2 py-2">Company</th>
                          <th className="px-2 py-2">Contact</th>
                          <th className="px-2 py-2">Subject</th>
                          <th className="px-2 py-2">Status</th>
                          <th className="px-2 py-2 text-right">Changed by you</th>
                          <th className="px-2 py-2">
                            <span className="sr-only">Open</span>
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {queue.data.items.map((d) => {
                          const st = OUTREACH_STATUS_META[d.status];
                          const primary = d.actions[0];
                          return (
                            <tr key={d.id} className="border-t border-black/[0.05] align-top">
                              <td className="px-2 py-3">
                                <p className="font-medium text-slate-900">{d.company_name}</p>
                                <p className="text-[12px] text-slate-400">{d.domain}</p>
                              </td>
                              <td className="px-2 py-3">
                                <p className="font-medium text-slate-900">{d.contact_name}</p>
                                <p className="text-[12px] text-slate-500">
                                  {d.recipient_email ?? "No address"}
                                </p>
                              </td>
                              <td className="max-w-[260px] px-2 py-3">
                                <p className="line-clamp-2 text-slate-800">{d.subject}</p>
                                {d.versions > 0 && (
                                  <p className="text-[12px] text-slate-400">
                                    {d.versions} edit{d.versions === 1 ? "" : "s"}
                                  </p>
                                )}
                              </td>
                              <td className="px-2 py-3">
                                <StatusBadge label={st.label} tone={st.tone} />
                              </td>
                              <td className="px-2 py-3 text-right">
                                {d.disagreement_score !== null && d.disagreement_level ? (
                                  <>
                                    <p className="text-[15px] font-semibold text-slate-900 tabular-nums">
                                      {d.disagreement_score}
                                    </p>
                                    <p className="text-[12px] text-slate-500">
                                      {DISAGREEMENT_LEVEL_META[d.disagreement_level].label}
                                    </p>
                                  </>
                                ) : (
                                  <span className="text-[12px] text-slate-400">Not edited</span>
                                )}
                              </td>
                              <td className="px-2 py-3 text-right">
                                <Button
                                  size="sm"
                                  variant={primary === "send" ? "default" : "outline"}
                                  asChild
                                >
                                  <Link href={`/outreach/${d.id}`}>
                                    {primary ? ACTION_LABEL[primary] : "View"}
                                  </Link>
                                </Button>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                ))}
            </div>
          </SectionCard>
        </TabsContent>
      </Tabs>
    </div>
  );
}

function SetupNote({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-3 rounded-2xl bg-amber-500/[0.08] px-4 py-3 text-[13.5px] text-amber-900">
      <CircleAlert className="mt-0.5 size-4 shrink-0 text-amber-600" />
      <div>
        <p className="font-semibold">{title}</p>
        <p className="mt-0.5 leading-relaxed">{children}</p>
      </div>
    </div>
  );
}
