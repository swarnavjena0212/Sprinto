"use client";

import { useState } from "react";
import { ExternalLink, Info, ShieldCheck } from "lucide-react";
import { StatusBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { api } from "@/lib/api/endpoints";
import { DIMENSION_STATUS_META, QUALIFICATION_META } from "@/lib/api/labels";
import type { ApiAssessment, IcpDimensionKey } from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import { plain, plainQuote } from "@/lib/plain";
import { cn } from "@/lib/utils";
import { ErrorState, LoadingState } from "./api-states";
import { linkTo } from "./proof";

/** The ICP, as the questions the score answers. */
const CHECKS: { key: IcpDimensionKey; question: string }[] = [
  { key: "business_model_fit", question: "Do they sell software to businesses?" },
  { key: "enterprise_orientation", question: "Do they sell to large companies?" },
  { key: "compliance_relevance", question: "Do security and compliance matter to them?" },
  { key: "company_stage", question: "Are they at the right stage of growth?" },
];

/** Their own sentence in quotes; words we counted, or a page we found, said as such. */
const shown = (text: string) =>
  text.startsWith("Matched phrases: ")
    ? `Words found on their site: ${text.slice(17).replaceAll('"', "")}`
    : text.startsWith("Public security page: ")
      ? text
      : `“${text}”`;

/** The button beside a company that opens how its score was made. */
export function ScoreReason({ companyId, name }: { companyId: string; name: string }) {
  const [open, setOpen] = useState(false);
  const a = useApi(open ? `why:${companyId}` : null, (s) => api.getAssessment(companyId, s));

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button variant="outline" size="sm" aria-label={`Why this score for ${name}`}>
          <Info /> Why this score
        </Button>
      </SheetTrigger>
      <SheetContent className="gap-0 overflow-y-auto bg-white p-6 data-[side=right]:w-full data-[side=right]:sm:max-w-xl sm:p-8">
        <SheetTitle className="pr-8 text-[24px] font-semibold tracking-[-0.02em] text-slate-900">
          Why {name}?
        </SheetTitle>
        <SheetDescription className="mt-1 text-[15px] text-slate-600">
          How well they match Sprinto&apos;s ideal customer (ICP).
        </SheetDescription>
        <div className="mt-5">
          {a.status === "loading" && <LoadingState />}
          {a.status === "error" && <ErrorState error={a.error} onRetry={a.reload} />}
          {a.status === "success" &&
            (a.data ? (
              <Reason a={a.data} />
            ) : (
              <p className="text-[15px] text-slate-600">This company has no score yet.</p>
            ))}
        </div>
      </SheetContent>
    </Sheet>
  );
}

function Reason({ a }: { a: ApiAssessment }) {
  const evidence = new Map(a.evidence.map((e) => [e.id, e]));
  const { weights, dimension_points: points, thresholds } = a.scoring_details;
  const status = QUALIFICATION_META[a.qualification_status];
  const unknown = CHECKS.some(({ key }) => a.dimensions[key]?.status === "unknown");
  const highButUnsure =
    a.qualification_status === "needs_review" &&
    a.icp_score !== null &&
    thresholds?.qualified !== undefined &&
    a.icp_score >= thresholds.qualified;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="text-[44px] leading-none font-semibold tracking-[-0.03em] text-slate-900 tabular-nums">
          {a.icp_score ?? "—"}
          <span className="ml-1.5 text-[17px] font-medium tracking-normal text-slate-500">
            / 100 ICP score
          </span>
        </p>
        <StatusBadge label={status.label} tone={status.tone} />
      </div>
      {highButUnsure && (
        <p className="text-[15px] leading-relaxed text-slate-700">
          The score is high, but some facts are missing, so the AI asks you to decide.
        </p>
      )}

      <ol className="divide-y divide-slate-200 border-y border-slate-200">
        {CHECKS.map(({ key, question }) => {
          const d = a.dimensions[key];
          if (!d) return null;
          const meta = DIMENSION_STATUS_META[d.status];
          const known = d.status !== "unknown";
          // The same sentence can be stored from two pages: show it once.
          const proof = new Map(
            d.evidence_ids.flatMap((id) => {
              const e = evidence.get(id);
              return e ? [[plainQuote(e.excerpt), e] as const] : [];
            }),
          );
          const weight = weights?.[key];
          return (
            <li key={key} className="py-4">
              <div className="flex items-start justify-between gap-3">
                <h3 className="text-[16px] font-semibold text-slate-900">{question}</h3>
                <StatusBadge label={known ? meta.label : "Not found"} tone={meta.tone} />
              </div>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-100" aria-hidden>
                <div
                  className={cn("h-full rounded-full", meta.bar)}
                  style={{ width: `${points?.[key] ?? 0}%` }}
                />
              </div>
              <p className="mt-1.5 text-[13px] text-slate-600 tabular-nums">
                {known ? `${points?.[key] ?? "—"} out of 100` : "Left out of the score"}
                {weight !== undefined && ` · weight ${Math.round(weight * 100)}%`}
              </p>
              <p className="mt-2 text-[15px] leading-relaxed text-slate-800">
                {plain(d.reasoning)}
              </p>
              {proof.size > 0 && (
                <div className="mt-3 rounded-2xl border border-emerald-700/20 px-4 py-3">
                  <h4 className="flex items-center gap-1.5 text-[14px] font-semibold text-slate-900">
                    <ShieldCheck className="size-4 text-emerald-700" /> Evidence for this rating
                  </h4>
                  <ul className="mt-2 space-y-3">
                    {[...proof].map(([quote, e]) => (
                      <li key={e.id} className="text-[14px] leading-relaxed">
                        <p className="line-clamp-3 break-words text-slate-800">{shown(quote)}</p>
                        <a
                          href={linkTo({ url: e.source_url, quote: e.excerpt })}
                          target="_blank"
                          rel="noreferrer"
                          className="mt-0.5 inline-flex items-center gap-1.5 font-medium break-all text-blue-700 hover:underline"
                        >
                          {e.source_url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "")}
                          <ExternalLink className="size-3.5 shrink-0" />
                        </a>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {known && proof.size === 0 && (
                <p className="mt-2 text-[14px] text-slate-600">
                  No page was linked to this rating, so check it yourself.
                </p>
              )}
            </li>
          );
        })}
      </ol>

      <p className="text-[14px] leading-relaxed text-slate-600">
        The AI rates each check from what it read. Fixed weights turn the ratings into the score.
        {unknown && " A check with no information is left out, not counted against them."}
      </p>
    </div>
  );
}
