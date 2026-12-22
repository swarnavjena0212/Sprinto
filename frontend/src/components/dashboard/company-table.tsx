"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Ban,
  Mail,
  Search,
  SearchCheck,
  Users,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { CompanyLogo } from "@/components/shared/company-logo";
import { StatusBadge } from "@/components/shared/status-badge";
import {
  ACTION_META,
  FUNDING_RANK,
  INTENT_META,
  INTENT_RANK,
  QUALIFICATION_META,
  RESEARCH_META,
} from "@/lib/labels";
import { priorityScore } from "@/lib/priority";
import type { Company, IntentLevel, QualificationStatus, RecommendedAction } from "@/lib/types";
import { cn } from "@/lib/utils";

const ACTION_STYLE: Record<RecommendedAction, { icon: LucideIcon; className: string }> = {
  contact: { icon: Mail, className: "glyph glyph-green" },
  research_further: { icon: SearchCheck, className: "glyph glyph-cyan" },
  human_review: { icon: Users, className: "glyph glyph-orange" },
  reject: { icon: Ban, className: "bg-slate-200 text-slate-700" },
};

function ActionChip({ action, label }: { action: RecommendedAction; label: string }) {
  const { icon: Icon, className } = ACTION_STYLE[action];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold whitespace-nowrap",
        className,
      )}
    >
      <Icon className="size-3.5" />
      {label}
    </span>
  );
}

/** Score bar coloured by band: green ≥ 75, amber 50–74, red < 50. */
function ScoreBar({ score }: { score: number | null }) {
  if (score === null) return <p className="text-xs text-muted-foreground">Score pending</p>;
  const color = score >= 75 ? "bg-emerald-500" : score >= 50 ? "bg-amber-500" : "bg-rose-500";
  return (
    <div className="flex items-center gap-2" title={`ICP score ${score}/100 (illustrative)`}>
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-slate-100">
        <div className={cn("h-full rounded-full", color)} style={{ width: `${score}%` }} />
      </div>
      <span className="text-xs font-semibold tabular-nums text-slate-700">{score}</span>
    </div>
  );
}

type SortKey = "priority" | "name" | "funding" | "icp" | "intent";
type SortDir = "asc" | "desc";

const SORTERS: Record<SortKey, (c: Company) => number | string> = {
  priority: priorityScore,
  name: (c) => c.name.toLowerCase(),
  funding: (c) => FUNDING_RANK[c.fundingStage],
  icp: (c) => c.icp.score ?? -1,
  intent: (c) => INTENT_RANK[c.intent],
};

function SortHeader({
  label,
  sortKey,
  sort,
  onSort,
}: {
  label: string;
  sortKey: SortKey;
  sort: { key: SortKey; dir: SortDir };
  onSort: (key: SortKey) => void;
}) {
  const active = sort.key === sortKey;
  const Icon = !active ? ArrowUpDown : sort.dir === "asc" ? ArrowUp : ArrowDown;
  return (
    <button
      type="button"
      onClick={() => onSort(sortKey)}
      className={cn(
        "-ml-1 inline-flex items-center gap-1 rounded px-1 py-0.5 hover:bg-slate-100",
        active ? "text-slate-900" : "",
      )}
      aria-label={`Sort by ${label}`}
    >
      {label}
      <Icon className={cn("size-3", active ? "text-indigo-600" : "text-slate-500")} />
    </button>
  );
}

export function CompanyTable({ companies }: { companies: Company[] }) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [icpFilter, setIcpFilter] = useState<QualificationStatus | "all">("all");
  const [intentFilter, setIntentFilter] = useState<IntentLevel | "all">("all");
  const [sort, setSort] = useState<{ key: SortKey; dir: SortDir }>({
    key: "priority",
    dir: "desc",
  });

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = companies.filter(
      (c) =>
        (icpFilter === "all" || c.icp.status === icpFilter) &&
        (intentFilter === "all" || c.intent === intentFilter) &&
        (!q || [c.name, c.domain, c.industry].some((v) => v.toLowerCase().includes(q))),
    );
    const get = SORTERS[sort.key];
    const factor = sort.dir === "asc" ? 1 : -1;
    return [...filtered].sort((a, b) => {
      const va = get(a);
      const vb = get(b);
      return (va < vb ? -1 : va > vb ? 1 : 0) * factor;
    });
  }, [companies, query, icpFilter, intentFilter, sort]);

  function onSort(key: SortKey) {
    setSort((s) =>
      s.key === key
        ? { key, dir: s.dir === "asc" ? "desc" : "asc" }
        : { key, dir: key === "name" ? "asc" : "desc" },
    );
  }

  const filtersActive = query !== "" || icpFilter !== "all" || intentFilter !== "all";

  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="relative sm:w-64">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-slate-500" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter by name, domain, industry"
            aria-label="Filter companies"
            className="h-8 w-full rounded-md border bg-white pr-2 pl-8 text-sm outline-none placeholder:text-slate-500 focus:border-indigo-300 focus:ring-3 focus:ring-indigo-100"
          />
        </div>
        <Select value={icpFilter} onValueChange={(v) => setIcpFilter(v as typeof icpFilter)}>
          <SelectTrigger className="bg-white sm:w-48" aria-label="Filter by ICP fit">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All ICP fit statuses</SelectItem>
            {(Object.keys(QUALIFICATION_META) as QualificationStatus[]).map((k) => (
              <SelectItem key={k} value={k}>
                {QUALIFICATION_META[k].label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select
          value={intentFilter}
          onValueChange={(v) => setIntentFilter(v as typeof intentFilter)}
        >
          <SelectTrigger className="bg-white sm:w-44" aria-label="Filter by buying intent">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All intent levels</SelectItem>
            {(Object.keys(INTENT_META) as IntentLevel[]).map((k) => (
              <SelectItem key={k} value={k}>
                {INTENT_META[k].label} intent
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {filtersActive && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setQuery("");
              setIcpFilter("all");
              setIntentFilter("all");
            }}
          >
            <X /> Clear
          </Button>
        )}
        <span className="text-xs text-muted-foreground sm:ml-auto">
          {rows.length} of {companies.length} companies
          {sort.key === "priority" && " · sorted by priority"}
        </span>
      </div>

      <div className="overflow-hidden rounded-2xl ring-1 ring-black/[0.06] bg-white">
        <Table>
          <TableHeader>
            <TableRow className="bg-slate-50 text-xs hover:bg-slate-50">
              <TableHead className="pl-4">
                <SortHeader label="Company" sortKey="name" sort={sort} onSort={onSort} />
              </TableHead>
              <TableHead>Industry</TableHead>
              <TableHead>
                <SortHeader label="Funding Stage" sortKey="funding" sort={sort} onSort={onSort} />
              </TableHead>
              <TableHead>
                <SortHeader label="ICP Fit" sortKey="icp" sort={sort} onSort={onSort} />
              </TableHead>
              <TableHead>
                <SortHeader label="Buying Intent" sortKey="intent" sort={sort} onSort={onSort} />
              </TableHead>
              <TableHead>Research Status</TableHead>
              <TableHead className="pr-4">Recommended Action</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.length === 0 && (
              <TableRow>
                <TableCell colSpan={7} className="py-10 text-center text-sm text-muted-foreground">
                  No companies match these filters.
                </TableCell>
              </TableRow>
            )}
            {rows.map((c) => {
              const icp = QUALIFICATION_META[c.icp.status];
              const intent = INTENT_META[c.intent];
              const research = RESEARCH_META[c.researchStatus];
              const action = ACTION_META[c.recommendedAction];
              return (
                <TableRow
                  key={c.id}
                  onClick={() => router.push(`/companies/${c.id}`)}
                  className="cursor-pointer"
                >
                  <TableCell className="pl-4">
                    <div className="flex items-center gap-3">
                      <CompanyLogo id={c.id} name={c.name} size="sm" />
                      <div className="min-w-0">
                        <Link
                          href={`/companies/${c.id}`}
                          onClick={(e) => e.stopPropagation()}
                          className="font-medium text-slate-900 hover:text-indigo-700 hover:underline"
                        >
                          {c.name}
                        </Link>
                        <div className="text-xs text-muted-foreground">{c.domain}</div>
                      </div>
                    </div>
                  </TableCell>
                  <TableCell className="text-slate-700">{c.industry}</TableCell>
                  <TableCell className="text-slate-700">{c.fundingStage}</TableCell>
                  <TableCell>
                    <div className="space-y-1">
                      <StatusBadge label={icp.label} tone={icp.tone} />
                      <ScoreBar score={c.icp.score} />
                    </div>
                  </TableCell>
                  <TableCell>
                    <StatusBadge label={intent.label} tone={intent.tone} />
                  </TableCell>
                  <TableCell>
                    <StatusBadge label={research.label} tone={research.tone} dot={false} />
                  </TableCell>
                  <TableCell className="pr-4">
                    <ActionChip action={c.recommendedAction} label={action.label} />
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
