"use client";

import Link from "next/link";
import { useState } from "react";
import type { EmailHistoryRow, OutreachInsights } from "@/lib/api/types";
import { formatDateTime } from "@/lib/labels";
import { cn } from "@/lib/utils";

const CARD = "rounded-[24px] bg-white p-5 shadow-[0_1px_3px_rgba(0,0,0,0.06)] sm:p-6";

function weekLabel(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
  });
}

export function WeeklyDisagreement({ data }: { data: OutreachInsights }) {
  return (
    <section className={CARD}>
      <h2 className="text-[19px] font-semibold tracking-[-0.01em] text-slate-900">
        Disagreement score by week
      </h2>
      <p className="mt-1 max-w-3xl text-[13.5px] leading-relaxed text-slate-500">
        0 = sent untouched, 100 = rejected. Lower is better. Needs at least {data.min_emails} emails a week.
      </p>
      {data.weekly.length === 0 ? (
        <p className="mt-4 text-[14px] text-slate-400">
          Appears after you send or reject your first email.
        </p>
      ) : (
        <div className="-mx-2 mt-4 overflow-x-auto">
          <table className="w-full min-w-[560px] text-[14px]">
            <thead>
              <tr className="bg-black/[0.025] text-left text-[12.5px] font-medium text-slate-500">
                <th className="rounded-l-xl px-3 py-2">Week of</th>
                <th className="px-3 py-2">Kind of person</th>
                <th className="px-3 py-2 text-right">Emails</th>
                <th className="rounded-r-xl px-3 py-2 text-right">Disagreement</th>
              </tr>
            </thead>
            <tbody>
              {data.weekly.map((r) => (
                <tr key={`${r.week_of}:${r.persona}`} className="border-b border-black/[0.05]">
                  <td className="px-3 py-3 text-slate-800">{weekLabel(r.week_of)}</td>
                  <td className="px-3 py-3 text-slate-800">{r.persona}</td>
                  <td className="px-3 py-3 text-right text-slate-800 tabular-nums">
                    {r.emails}
                    {r.rejected > 0 && (
                      <span className="ml-1 text-[12px] text-slate-400">
                        ({r.rejected} rejected)
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-3 text-right tabular-nums">
                    {r.disagreement !== null ? (
                      <span className="font-semibold text-slate-900">{r.disagreement}</span>
                    ) : (
                      <span className="text-slate-500">Needs {r.needs} more</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function EmailScores({ data }: { data: OutreachInsights }) {
  const chronological = [...data.emails].sort((a, b) => a.number - b.number);
  const scored = chronological.filter((e) => e.quality_score !== null);
  return (
    <section className={CARD}>
      <h2 className="text-[19px] font-semibold tracking-[-0.01em] text-slate-900">
        Score of each email
      </h2>
      <p className="mt-1 text-[13.5px] text-slate-500">
        {scored.length > 0
          ? `First score ${data.first_score}, latest ${data.latest_score}, best ${data.best_score}.`
          : "Each email you send gets a quality score out of 100. They appear here."}
      </p>
      {scored.length > 0 && <ScoreLine points={scored} />}
      {data.emails.length > 0 && (
        <div className="-mx-2 mt-4 overflow-x-auto">
          <table className="w-full min-w-[760px] text-[14px]">
            <thead>
              <tr className="bg-black/[0.025] text-left text-[12.5px] font-medium text-slate-500">
                <th className="rounded-l-xl px-3 py-2">No.</th>
                <th className="px-3 py-2">Subject</th>
                <th className="px-3 py-2">Company</th>
                <th className="px-3 py-2">What you did</th>
                <th className="px-3 py-2">Test sent to</th>
                <th className="rounded-r-xl px-3 py-2 text-right">Score</th>
              </tr>
            </thead>
            <tbody>
              {data.emails.map((e) => (
                <tr key={e.send_id} className="border-b border-black/[0.05]">
                  <td className="px-3 py-3 text-slate-500 tabular-nums">{e.number}</td>
                  <td className="max-w-[320px] px-3 py-3">
                    <Link
                      href={`/outreach/${e.draft_id}`}
                      className="text-slate-900 underline decoration-black/20 underline-offset-4 hover:decoration-indigo-600"
                    >
                      {e.subject}
                    </Link>
                  </td>
                  <td className="px-3 py-3 text-slate-800">{e.company_name}</td>
                  <td className="px-3 py-3 text-slate-800">{e.what_you_did}</td>
                  <td className="px-3 py-3 break-all text-slate-800">
                    {e.sent_to}
                    {!e.is_test && (
                      <span className="ml-1 text-[12px] text-amber-700">(prospect)</span>
                    )}
                  </td>
                  <td className="px-3 py-3 text-right tabular-nums">
                    {e.quality_score !== null ? (
                      <span className="font-semibold text-slate-900">{e.quality_score}</span>
                    ) : (
                      <span className="text-[12.5px] text-slate-400">
                        {e.quality_status === "pending" ? "Scoring…" : "Not scored"}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** One series: quality score (0–100) per sent email, in send order. */
function ScoreLine({ points }: { points: EmailHistoryRow[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 1000;
  const H = 240;
  const pad = { l: 44, r: 40, t: 18, b: 30 };
  const iw = W - pad.l - pad.r;
  const ih = H - pad.t - pad.b;
  const x = (i: number) => pad.l + (points.length === 1 ? iw / 2 : (i / (points.length - 1)) * iw);
  const y = (v: number) => pad.t + ih - (v / 100) * ih;
  const path = points
    .map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.quality_score ?? 0).toFixed(1)}`)
    .join(" ");
  const last = points[points.length - 1];
  const h = hover !== null ? points[hover] : null;

  return (
    <div className="relative mt-4">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="h-auto w-full"
        role="img"
        aria-label={`Quality score of ${points.length} sent emails; latest ${last.quality_score}.`}
        onMouseLeave={() => setHover(null)}
      >
        {[0, 50, 100].map((g) => (
          <g key={g}>
            <line x1={pad.l} x2={W - pad.r} y1={y(g)} y2={y(g)} stroke="rgba(0,0,0,0.07)" />
            <text x={pad.l - 10} y={y(g) + 4} textAnchor="end" fontSize="12" fill="#64748b">
              {g}
            </text>
          </g>
        ))}
        {points.map((p, i) => (
          <text key={p.send_id} x={x(i)} y={H - 8} textAnchor="middle" fontSize="12" fill="#64748b">
            {p.number}
          </text>
        ))}
        {hover !== null && (
          <line
            x1={x(hover)}
            x2={x(hover)}
            y1={pad.t}
            y2={pad.t + ih}
            stroke="rgba(0,0,0,0.15)"
            strokeDasharray="3 3"
          />
        )}
        <path d={path} fill="none" stroke="#4f46e5" strokeWidth="2" strokeLinejoin="round" />
        {points.map((p, i) => (
          <circle
            key={p.send_id}
            cx={x(i)}
            cy={y(p.quality_score ?? 0)}
            r={hover === i ? 6 : 4.5}
            fill="#4f46e5"
            stroke="#fff"
            strokeWidth="2"
          />
        ))}
        <text
          x={x(points.length - 1)}
          y={y(last.quality_score ?? 0) - 12}
          textAnchor="middle"
          fontSize="14"
          fontWeight="600"
          fill="#0f172a"
        >
          {last.quality_score}
        </text>
        {points.map((p, i) => (
          <rect
            key={p.send_id}
            x={x(i) - Math.max(iw / Math.max(points.length - 1, 1) / 2, 20)}
            y={pad.t}
            width={Math.max(iw / Math.max(points.length - 1, 1), 40)}
            height={ih}
            fill="transparent"
            onMouseEnter={() => setHover(i)}
          />
        ))}
      </svg>
      {h && hover !== null && (
        <div
          className={cn(
            "pointer-events-none absolute top-2 z-10 w-60 rounded-2xl bg-white/95 px-3 py-2 text-[12.5px] shadow-lg ring-1 ring-black/5 backdrop-blur",
          )}
          style={{
            left: `clamp(0px, calc(${(x(hover) / W) * 100}% - 7.5rem), calc(100% - 15rem))`,
          }}
        >
          <p className="font-semibold text-slate-900">
            #{h.number} · {h.quality_score} / 100
          </p>
          <p className="truncate text-slate-600">{h.subject}</p>
          <p className="text-slate-500">
            {h.company_name} · {h.what_you_did} · {formatDateTime(h.sent_at)}
          </p>
        </div>
      )}
    </div>
  );
}
