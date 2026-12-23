"use client";

import { useState } from "react";
import { BadgeCheck, Check, ExternalLink, UserRound } from "lucide-react";
import type { ApiAssessment, PipelineRun, RunTop } from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { Big, DemoOnly, Waiting } from "./bits";
import { Box } from "./box-title";
import { CountUp } from "./count-up";
import { Galaxy } from "./galaxy";
import { ScoreRing } from "./ring";

const MAX_REASONS = 2;
const MAX_SOURCES = 2;

/** The web pages behind the strong points, one link each. */
function sourcesOf(t: RunTop, a: ApiAssessment | undefined): string[] {
  const strong = Object.values(a?.dimensions ?? {}).filter((d) => d.status === "strong");
  const ids = new Set(strong.flatMap((d) => d.evidence_ids));
  const pages = [
    ...(a?.evidence ?? []).filter((e) => ids.has(e.id)).map((e) => e.source_url),
    ...t.proof.map((p) => p.url),
  ].map((u) => u.replace(/\/+$/, ""));
  return [...new Set(pages)].filter((u) => /^https?:\/\//.test(u)).slice(0, MAX_SOURCES);
}

const pageName = (url: string) => url.replace(/^https?:\/\/(www\.)?/, "");

export function CompaniesBox({
  run,
  fits,
}: {
  run: PipelineRun | null | undefined;
  fits: Record<string, ApiAssessment>;
}) {
  const [all, setAll] = useState(false);
  const top = run?.top ?? [];
  const scored = run?.companies.filter((c) => c.score !== null).length ?? 0;
  const showAll = all || (top.length === 0 && scored > 0);
  return (
    <Box
      title="ICP-fit companies"
      icon={BadgeCheck}
      glyph="glyph-blue"
      tint="#0071e3"
      wide
      className="wall-wide"
      face={
        top.length === 0 ? (
          <Big>
            <CountUp value={scored} />
          </Big>
        ) : (
          <ul className="grid w-full grid-cols-3 gap-2">
            {top.map((t) => (
              <li key={t.company_id} className="wall-pop flex min-w-0 flex-col items-center gap-3">
                <ScoreRing score={t.score} big />
                <span className="w-full truncate text-[17px] font-semibold text-slate-900">
                  {t.name}
                </span>
              </li>
            ))}
          </ul>
        )
      }
      aside={
        top.length > 0 && (
          <div className="flex rounded-full bg-slate-100 p-1 text-[13px] font-semibold">
            {[false, true].map((v) => (
              <button
                key={String(v)}
                type="button"
                aria-pressed={showAll === v}
                onClick={() => setAll(v)}
                className={cn(
                  "min-h-7 rounded-full px-2.5 whitespace-nowrap",
                  showAll === v ? "bg-white text-slate-900 shadow-sm" : "text-slate-600",
                )}
              >
                {v ? `All ${scored}` : `Top ${top.length}`}
              </button>
            ))}
          </div>
        )
      }
    >
      {showAll ? (
        <>
          <Galaxy run={run} />
          <p className="wall-note text-center">Closer to Sprinto = better fit</p>
        </>
      ) : top.length === 0 ? (
        <Waiting icon={BadgeCheck}>The best companies appear here</Waiting>
      ) : (
        <ol className="wall-scroll grid gap-3 md:grid-cols-3">
          {top.map((t) => (
            <Company key={t.company_id} t={t} fit={fits[t.company_id]} />
          ))}
        </ol>
      )}
    </Box>
  );
}

function Company({ t, fit }: { t: RunTop; fit: ApiAssessment | undefined }) {
  const reasons = fit?.supporting_reasons.length
    ? fit.supporting_reasons.slice(0, MAX_REASONS)
    : t.why
      ? [t.why.split(/(?<=\.)\s/)[0]]
      : [];
  return (
    <li
      title={t.why ?? undefined}
      className="wall-pop flex flex-1 flex-col gap-3 rounded-[18px] bg-slate-50 p-4"
    >
      <div className="flex items-center gap-3">
        <ScoreRing score={t.score} />
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-[19px] font-semibold tracking-[-0.02em] text-slate-900">
            {t.name}
          </h3>
          {t.contact_name && (
            <p className="mt-0.5 flex items-center gap-1.5 text-[13.5px] text-slate-700">
              <UserRound aria-hidden className="size-3.5 shrink-0" />
              <span className="truncate" title={t.contact_title ?? undefined}>
                {t.contact_name}
              </span>
              <DemoOnly />
            </p>
          )}
        </div>
      </div>
      <ul className="space-y-1">
        {reasons.map((r) => (
          <li key={r} className="flex gap-1.5 text-[14px] leading-snug text-slate-800">
            <Check
              aria-hidden
              className="mt-0.5 size-4 shrink-0 text-emerald-600"
              strokeWidth={3}
            />
            <span>{r.replace(/\.$/, "")}</span>
          </li>
        ))}
      </ul>
      <p className="flex flex-wrap gap-x-3 gap-y-1">
        {sourcesOf(t, fit).map((url) => (
          <a
            key={url}
            href={url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex max-w-full items-center gap-1 text-[13px] font-medium text-blue-700 hover:underline"
          >
            <span className="truncate">{pageName(url)}</span>
            <ExternalLink aria-hidden className="size-3 shrink-0" />
          </a>
        ))}
      </p>
    </li>
  );
}
