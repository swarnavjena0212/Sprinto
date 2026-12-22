"use client";

import { plainQuote } from "@/lib/plain";
import { useRef } from "react";
import { ExternalLink, Globe, LoaderCircle, ScanSearch } from "lucide-react";
import { SectionCard } from "@/components/shared/section-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { api } from "@/lib/api/endpoints";
import {
  EXECUTION_META,
  FIELD_LABEL,
  FIELD_STATUS_META,
  LIVE_RESEARCH_META,
  RETRIEVAL_META,
} from "@/lib/api/labels";
import type { CompanyResearch } from "@/lib/api/types";
import { usePolling } from "@/lib/api/use-polling";
import { formatDateTime } from "@/lib/labels";
import { EmptyState, ErrorState, LoadingState } from "./api-states";

const PAGE_LABEL: Record<string, string> = {
  homepage: "Homepage",
  about: "About",
  product: "Product",
  solutions: "Solutions",
  customers: "Customers",
  industries: "Industries",
  security: "Security",
  trust: "Trust",
  careers: "Careers",
  news: "News",
  pricing: "Pricing",
};

/**
 * Website research for one company. Polls while a run is in progress, then stops.
 * `onFinished` fires once when a run this view watched goes from active to finished.
 */
export function LiveResearch({ id, onFinished }: { id: string; onFinished?: () => void }) {
  const sawActive = useRef(false);
  const research = usePolling<CompanyResearch>(
    `research:${id}`,
    (signal) => api.getResearch(id, signal),
    (r) => {
      const active = r.execution ? EXECUTION_META[r.execution.status].active : false;
      if (active) sawActive.current = true;
      else if (sawActive.current) {
        sawActive.current = false;
        onFinished?.();
      }
      return active;
    },
  );

  if (research.error && !research.data)
    return <ErrorState error={research.error} onRetry={research.refresh} />;
  if (!research.data) return <LoadingState label="Loading website research…" />;

  const r = research.data;
  const ex = r.execution;
  const status = LIVE_RESEARCH_META[r.research_status];

  return (
    <div className="space-y-6">
      <SectionCard
        title={
          <span className="flex items-center gap-2">
            <ScanSearch className="size-4 text-indigo-600" /> Website research
          </span>
        }
        action={<StatusBadge label={status.label} tone={status.tone} />}
      >
        {!ex ? (
          <EmptyState title="Not researched yet">
            Submit this website on Find companies to research it.
          </EmptyState>
        ) : (
          <>
            <div className="mb-4 flex flex-wrap items-center gap-2 text-xs text-slate-600">
              <StatusBadge
                label={EXECUTION_META[ex.status].label}
                tone={EXECUTION_META[ex.status].tone}
              />
              {EXECUTION_META[ex.status].active && (
                <span className="inline-flex items-center gap-1">
                  <LoaderCircle className="size-3 animate-spin text-indigo-500" /> updating
                </span>
              )}
              {ex.completed_at && <span>Last run {formatDateTime(ex.completed_at)}</span>}
              {ex.error_details && <span className="text-rose-700">{ex.error_details}</span>}
            </div>
            {r.fields.length === 0 ? (
              <p className="text-sm text-slate-600">
                {EXECUTION_META[ex.status].active
                  ? "Results appear here when this run finishes."
                  : "No company information could be extracted, because the homepage was not retrieved."}
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b text-left text-xs font-semibold text-slate-500">
                      <th className="py-2 pr-3">Field</th>
                      <th className="py-2 pr-3">Value</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2">Source and excerpt</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {r.fields.map((f) => {
                      const m = FIELD_STATUS_META[f.status];
                      return (
                        <tr key={f.field} className="align-top">
                          <td className="py-2.5 pr-3 font-semibold whitespace-nowrap text-slate-800">
                            {FIELD_LABEL[f.field] ?? f.field}
                          </td>
                          <td className="py-2.5 pr-3 text-slate-900">
                            {f.value ?? <span className="text-slate-400">Not available</span>}
                          </td>
                          <td className="py-2.5 pr-3" title={m.hint}>
                            <StatusBadge label={m.label} tone={m.tone} />
                            {f.confidence && (
                              <p className="mt-1 text-[11px] text-slate-500">
                                {f.confidence} confidence · {f.method.replaceAll("_", " ")}
                              </p>
                            )}
                          </td>
                          <td className="max-w-md py-2.5 text-xs text-slate-600">
                            {f.source_url && (
                              <a
                                href={f.source_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 break-all text-indigo-600 hover:underline"
                              >
                                {f.source_url} <ExternalLink className="size-3 shrink-0" />
                              </a>
                            )}
                            {f.excerpt && (
                              <p className="mt-0.5 line-clamp-3 italic">“{plainQuote(f.excerpt)}”</p>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </SectionCard>

      {r.pages.length > 0 && (
        <SectionCard
          title={
            <span className="flex items-center gap-2">
              <Globe className="size-4 text-indigo-600" /> Pages read
            </span>
          }
        >
          <ul className="divide-y rounded-lg border">
            {r.pages.map((p) => {
              const m = RETRIEVAL_META[p.status];
              return (
                <li key={p.id} className="flex flex-wrap items-center gap-3 px-3 py-2 text-sm">
                  <span className="w-20 shrink-0 text-xs font-semibold text-slate-600">
                    {PAGE_LABEL[p.page_type] ?? p.page_type}
                  </span>
                  <div className="min-w-0 flex-1">
                    <a
                      href={p.final_url ?? p.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="block truncate font-mono text-[13px] text-indigo-600 hover:underline"
                    >
                      {p.final_url ?? p.url}
                    </a>
                    <p className="truncate text-xs text-slate-600">
                      {p.failure_reason ??
                        `${p.title ?? "Untitled"} · ${p.text_length.toLocaleString()} characters of text`}
                    </p>
                  </div>
                  {p.http_status && (
                    <span className="text-xs text-slate-500 tabular-nums">
                      HTTP {p.http_status}
                    </span>
                  )}
                  <StatusBadge label={m.label} tone={m.tone} />
                </li>
              );
            })}
          </ul>
        </SectionCard>
      )}
    </div>
  );
}
