"use client";

import { TrendingUp as SignalsHeroIcon } from "lucide-react";
import { LiveHero } from "@/components/shared/live-hero";
import Link from "next/link";
import { useState } from "react";
import { Activity, Flame, Radio, Sparkles, UserCheck } from "lucide-react";
import { SectionCard } from "@/components/shared/section-card";
import { StatTile } from "@/components/shared/stat-tile";
import { StatusBadge } from "@/components/shared/status-badge";
import { api } from "@/lib/api/endpoints";
import {
  FRESHNESS_META,
  QUALIFICATION_META,
  SIGNAL_CATEGORY_META,
  SIGNAL_STATUS_META,
} from "@/lib/api/labels";
import type { SignalCategory, SignalsOverview } from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import { formatDate } from "@/lib/labels";
import { cn } from "@/lib/utils";
import { EmptyState, ErrorState, LoadingState } from "./api-states";
import { CATEGORIES, FilterChip } from "./signal-panel";

export function useSignalsOverview(category?: SignalCategory) {
  return useApi(`signals-overview:${category ?? "all"}`, (s) => api.signalsOverview(category, s));
}

export function SignalMetrics({ data }: { data: SignalsOverview }) {
  const tiles = [
    {
      label: "Signals discovered",
      value: data.total_signals,
      icon: Radio,
      tone: "blue" as const,
    },
    {
      label: "Fresh (≤ 30 days)",
      value: data.fresh_signals,
      icon: Sparkles,
      tone: "green" as const,
    },
    {
      label: "High strength",
      value: data.high_strength_signals,
      icon: Flame,
      tone: "red" as const,
    },
    {
      label: "Requiring review",
      value: data.signals_requiring_review,
      icon: UserCheck,
      tone: "orange" as const,
    },
    {
      label: "Companies with recent activity",
      value: data.companies_with_recent_activity,
      icon: Activity,
      tone: "cyan" as const,
    },
  ];
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
      {tiles.map((t) => (
        <StatTile key={t.label} label={t.label} value={t.value} icon={t.icon} tone={t.tone} />
      ))}
    </div>
  );
}

export function LiveSignalsOverview() {
  const [category, setCategory] = useState<SignalCategory | undefined>();
  const overview = useSignalsOverview(category);

  return (
    <div className="space-y-6">
      <LiveHero
        icon={SignalsHeroIcon}
        glyph="glyph-green"
        section="Buying signals"
        title="Who needs it"
        accent="right now"
      >
        News that gives a company a reason to buy now, such as funding or security hiring.
      </LiveHero>

      {(category || (overview.data?.total_signals ?? 0) > 0) && (
        <div className="flex flex-wrap gap-1.5">
          <FilterChip active={!category} onClick={() => setCategory(undefined)}>
            All categories
          </FilterChip>
          {CATEGORIES.map((c) => (
            <FilterChip key={c} active={category === c} onClick={() => setCategory(c)}>
              {SIGNAL_CATEGORY_META[c].label}
              {overview.status === "success" && !category && overview.data.by_category[c]
                ? ` · ${overview.data.by_category[c]}`
                : ""}
            </FilterChip>
          ))}
        </div>
      )}

      {overview.status === "loading" && <LoadingState />}
      {overview.status === "error" && (
        <ErrorState error={overview.error} onRetry={overview.reload} />
      )}
      {overview.status === "success" && (
        <>
          {overview.data.total_signals > 0 && <SignalMetrics data={overview.data} />}
          {overview.data.total_signals === 0 ? (
            <EmptyState title="No buying signals yet">
              Open a company that is a fit, then look for signals.{" "}
              <Link href="/qualification" className="font-semibold text-indigo-600 hover:underline">
                See companies
              </Link>
            </EmptyState>
          ) : (
            <div className="grid gap-6 xl:grid-cols-5">
              <SectionCard className="min-w-0 xl:col-span-2" title="Companies">
                <CompanySignalTable data={overview.data} />
              </SectionCard>
              <SectionCard className="min-w-0 xl:col-span-3" title="Latest signals">
                <RecentSignals data={overview.data} />
              </SectionCard>
            </div>
          )}
        </>
      )}
    </div>
  );
}

export function CompanySignalTable({ data, limit }: { data: SignalsOverview; limit?: number }) {
  const rows = limit ? data.companies.slice(0, limit) : data.companies;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-[11px] font-bold tracking-wide text-slate-500 uppercase">
            <th className="py-1.5 pr-2">Company</th>
            <th className="px-2">ICP fit</th>
            <th className="px-2">Signals</th>
            <th className="px-2">Strongest</th>
            <th className="px-2">Review</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((c) => (
            <tr key={c.company_id} className="border-t">
              <td className="py-2 pr-2">
                <Link
                  href={`/companies/${c.company_id}`}
                  className="font-semibold text-indigo-700 hover:underline"
                >
                  {c.company_name}
                </Link>
                <p className="text-xs text-slate-500">{c.domain}</p>
              </td>
              <td className="px-2">
                {c.icp_status ? (
                  <StatusBadge
                    label={QUALIFICATION_META[c.icp_status].label}
                    tone={QUALIFICATION_META[c.icp_status].tone}
                  />
                ) : (
                  "—"
                )}
              </td>
              <td className="px-2 tabular-nums">
                {c.signals}
                {c.fresh_signals > 0 && (
                  <span className="text-xs text-emerald-700"> ({c.fresh_signals} fresh)</span>
                )}
              </td>
              <td className="px-2 font-bold tabular-nums">{c.strongest_score ?? "—"}</td>
              <td className="px-2 tabular-nums">{c.needs_review || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function RecentSignals({ data, limit }: { data: SignalsOverview; limit?: number }) {
  const names = new Map(data.companies.map((c) => [c.company_id, c.company_name]));
  const items = limit ? data.recent_signals.slice(0, limit) : data.recent_signals;
  return (
    <ol className="space-y-2">
      {items.map((s) => (
        <li key={s.id} className="rounded-2xl bg-slate-50 p-3">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span
              className={cn(
                "rounded-md px-2 py-0.5 font-bold",
                SIGNAL_CATEGORY_META[s.category].color,
              )}
            >
              {SIGNAL_CATEGORY_META[s.category].label}
            </span>
            <StatusBadge
              label={SIGNAL_STATUS_META[s.effective_status].label}
              tone={SIGNAL_STATUS_META[s.effective_status].tone}
            />
            <StatusBadge
              label={FRESHNESS_META[s.freshness].label}
              tone={FRESHNESS_META[s.freshness].tone}
              dot={false}
            />
            <span className="ml-auto font-semibold text-slate-600">
              {s.published_at ? formatDate(s.published_at) : "date unknown"}
            </span>
          </div>
          <p className="mt-1.5 text-sm text-slate-900">
            <Link
              href={`/companies/${s.company_id}`}
              className="font-bold text-indigo-700 hover:underline"
            >
              {names.get(s.company_id)}
            </Link>{" "}
            — {s.description}
          </p>
          <p className="mt-0.5 text-xs text-slate-600">
            Strength {s.signal_score ?? "—"}/100 · {s.confidence ?? "—"} confidence ·{" "}
            {s.source_name}
          </p>
        </li>
      ))}
    </ol>
  );
}
