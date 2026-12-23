"use client";

import Link from "next/link";
import {
  ArrowUpRight,
  BadgeCheck,
  CircleDashed,
  Globe,
  Radar,
  ScanSearch,
  Target,
} from "lucide-react";
import { CompanyLogo } from "@/components/shared/company-logo";
import { LiveHero } from "@/components/shared/live-hero";
import { StatTile } from "@/components/shared/stat-tile";
import { StatusBadge } from "@/components/shared/status-badge";
import { SectionCard } from "@/components/shared/section-card";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api/endpoints";
import { EXECUTION_META, QUALIFICATION_META } from "@/lib/api/labels";
import type { QualificationQueueItem } from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import { cn } from "@/lib/utils";
import { EmptyState, ErrorState, LoadingState } from "./api-states";
import { ScoreReason } from "./score-reason";

/** Counts shown above the table, all derived from the rows the backend returned. */
function summarise(rows: QualificationQueueItem[]) {
  return {
    total: rows.length,
    assessed: rows.filter((r) => r.assessment).length,
    qualified: rows.filter((r) => r.assessment?.qualification_status === "qualified").length,
    ready: rows.filter((r) => !r.assessment && !r.latest_run_status && r.research_completed).length,
    needsResearch: rows.filter((r) => !r.assessment && !r.research_completed).length,
  };
}

/** ICP fit score as a number with a thin bar; colour follows the same 75 / 50 bands as the legend. */
function ScoreCell({ score }: { score: number | null | undefined }) {
  if (score === null || score === undefined) return <span className="text-slate-300">—</span>;
  const bar = score >= 75 ? "bg-emerald-500" : score >= 50 ? "bg-amber-500" : "bg-rose-500";
  return (
    <div className="w-20">
      <span className="font-[family-name:var(--font-heading)] text-[18px] font-semibold tracking-[-0.02em] text-slate-900 tabular-nums">
        {score}
      </span>
      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-black/[0.06]" aria-hidden>
        <div className={cn("h-full rounded-full", bar)} style={{ width: `${score}%` }} />
      </div>
    </div>
  );
}

function AiStatus({ r }: { r: QualificationQueueItem }) {
  if (r.assessment) {
    const m = QUALIFICATION_META[r.assessment.qualification_status];
    return <StatusBadge label={m.label} tone={m.tone} />;
  }
  if (r.latest_run_status) {
    const m = EXECUTION_META[r.latest_run_status];
    return <StatusBadge label={m.label} tone={m.tone} />;
  }
  return r.research_completed ? (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-50 px-2.5 py-[3px] text-[12px] font-medium whitespace-nowrap text-indigo-700">
      <Target className="size-3.5" /> Ready to check
    </span>
  ) : (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-[3px] text-[12px] font-medium whitespace-nowrap text-amber-700">
      <Globe className="size-3.5" /> Website not read
    </span>
  );
}

export function LiveQualification() {
  const queue = useApi("qualification-overview", (s) => api.qualificationOverview(s));
  const counts = queue.status === "success" ? summarise(queue.data) : null;

  return (
    <div className="space-y-6">
      <LiveHero
        icon={BadgeCheck}
        glyph="glyph-cyan"
        section="Check fit"
        title="Is it"
        accent="a fit?"
        actions={
          <Button asChild size="lg">
            <Link href="/discovery">
              <Radar /> Find companies
            </Link>
          </Button>
        }
      />

      {counts && counts.total > 0 && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatTile
            label="Checked"
            value={counts.assessed}
            total={counts.total}
            icon={ScanSearch}
            tone="blue"
          />
          <StatTile
            label="Qualified"
            value={counts.qualified}
            total={counts.total}
            icon={BadgeCheck}
            tone="green"
          />
          <StatTile label="Ready to check" value={counts.ready} icon={Target} tone="purple" />
          <StatTile
            label="Need research"
            value={counts.needsResearch}
            icon={CircleDashed}
            tone="orange"
          />
        </div>
      )}

      <SectionCard title="Companies">
        {queue.status === "loading" && <LoadingState />}
        {queue.status === "error" && <ErrorState error={queue.error} onRetry={queue.reload} />}
        {queue.status === "success" &&
          (queue.data.length === 0 ? (
            <EmptyState title="No companies yet">
              Add companies on the Discovery page first.
            </EmptyState>
          ) : (
            <div className="-mx-2 overflow-x-auto">
              <table className="w-full border-separate border-spacing-y-1 text-sm">
                <thead>
                  <tr className="text-left text-[12px] font-semibold text-slate-500">
                    <th className="min-w-[240px] px-3 pb-1.5">Company</th>
                    <th className="px-3 pb-1.5">
                      <span className="sr-only">Why this score</span>
                    </th>
                    <th className="px-3 pb-1.5">Result</th>
                    <th className="px-3 pb-1.5">Score</th>
                    <th className="px-3 pb-1.5">Your decision</th>
                  </tr>
                </thead>
                <tbody>
                  {queue.data.map((r) => (
                    <tr
                      key={r.company_id}
                      className="group align-middle transition-colors [&>td]:bg-transparent [&>td]:transition-colors hover:[&>td]:bg-indigo-50/60 [&>td:first-child]:rounded-l-[14px] [&>td:last-child]:rounded-r-[14px]"
                    >
                      <td className="px-3 py-3">
                        <Link
                          href={`/companies/${r.company_id}`}
                          className="flex items-center gap-3 outline-none"
                        >
                          <CompanyLogo id={r.company_id} name={r.company_name} size="sm" />
                          <span className="min-w-0">
                            <span className="flex items-center gap-1 font-semibold whitespace-nowrap text-slate-900 group-hover:text-indigo-700">
                              {r.company_name}
                              <ArrowUpRight className="size-3.5 opacity-0 transition-opacity group-hover:opacity-100" />
                            </span>
                            <span className="block text-xs whitespace-nowrap text-slate-500">
                              {r.domain}
                            </span>
                          </span>
                        </Link>
                      </td>
                      <td className="px-3 py-3">
                        {r.assessment && (
                          <ScoreReason companyId={r.company_id} name={r.company_name} />
                        )}
                      </td>
                      <td className="px-3 py-3">
                        <AiStatus r={r} />
                      </td>
                      <td className="px-3 py-3">
                        <ScoreCell score={r.assessment?.icp_score} />
                      </td>
                      <td className="px-3 py-3 text-xs text-slate-700">
                        {r.reviewer_decision ? (
                          <>
                            <span className="capitalize">
                              {r.reviewer_decision.replaceAll("_", " ")}
                            </span>
                            {r.reviewer_status &&
                              ` → ${QUALIFICATION_META[r.reviewer_status].label}`}
                          </>
                        ) : (
                          <span className="text-slate-300">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
      </SectionCard>
    </div>
  );
}
