"use client";

import { useState } from "react";
import { Coins } from "lucide-react";
import { BoxTitle } from "./box-title";
import { COST_STEPS, money, type AiCall } from "./costs";
import { CountUp } from "./count-up";

const W = 480;
const H = 120;
const PAD = 6;

/** What the AI costs in total, growing call by call. Pointing at the line names each call. */
export function CostBox({
  calls,
  ready,
  companies,
}: {
  calls: AiCall[];
  ready: boolean;
  companies: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const sorted = [...calls].sort((a, b) => a.at.localeCompare(b.at));
  const totals = sorted.reduce<number[]>((all, c) => [...all, (all.at(-1) ?? 0) + c.usd], []);
  const total = totals.at(-1) ?? 0;

  const x = (i: number) => (i * W) / Math.max(1, totals.length);
  const y = (usd: number) => H - (usd / (total || 1)) * (H - PAD);
  const line = [0, ...totals].map((t, i) => `${i ? "L" : "M"} ${x(i)} ${y(t)}`).join(" ");
  const at = hover === null ? null : Math.min(hover, totals.length - 1);
  const call = at === null ? undefined : sorted[at];

  return (
    <section aria-label="AI cost" className="wall-box relative flex flex-col overflow-hidden">
      <div className="flex items-end justify-between gap-4 px-5 pt-5">
        <div>
          <BoxTitle icon={Coins} glyph="glyph-blue">
            Total AI cost
          </BoxTitle>
          <p className="wall-big mt-3">
            {calls.length || ready ? <CountUp value={total} format={money} /> : "…"}
          </p>
        </div>
        <p className="wall-note pb-1 text-right">
          <span className="block text-[24px] font-semibold text-slate-900 tabular-nums">
            {companies && calls.length ? money(total / companies) : "–"}
          </span>
          per company
        </p>
      </div>
      <div className="relative mt-3 min-h-24 flex-1">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          preserveAspectRatio="none"
          role="img"
          aria-label={`Total after ${calls.length} AI calls: ${money(total)}`}
          className="absolute inset-0 size-full"
          onPointerMove={(e) => {
            const box = e.currentTarget.getBoundingClientRect();
            const share = (e.clientX - box.left) / box.width;
            setHover(Math.max(0, Math.round(share * totals.length) - 1));
          }}
          onPointerLeave={() => setHover(null)}
        >
          <defs>
            <linearGradient id="wall-area" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#6e5ce6" stopOpacity=".32" />
              <stop offset="1" stopColor="#6e5ce6" stopOpacity=".06" />
            </linearGradient>
          </defs>
          <rect width={W} height={H} fill="transparent" />
          {totals.length > 0 && (
            <>
              <path d={`${line} L ${W} ${H} L 0 ${H} Z`} fill="url(#wall-area)" />
              <path
                d={line}
                fill="none"
                stroke="#0071e3"
                strokeWidth={3}
                strokeLinejoin="round"
                vectorEffect="non-scaling-stroke"
              />
            </>
          )}
          {at !== null && call && (
            <line
              x1={x(at + 1)}
              x2={x(at + 1)}
              y1={0}
              y2={H}
              stroke="#1d1d1f"
              opacity={0.4}
              vectorEffect="non-scaling-stroke"
            />
          )}
        </svg>
        {at !== null && call && (
          <p
            className="pointer-events-none absolute bottom-3 rounded-xl bg-slate-900 px-3 py-1.5 text-[14px] font-medium whitespace-nowrap text-white"
            style={
              at > totals.length / 2
                ? { right: `${100 - (x(at + 1) / W) * 100 + 2}%` }
                : { left: `${(x(at + 1) / W) * 100 + 2}%` }
            }
          >
            {COST_STEPS[call.step]}: {call.estimated && "≈ "}
            {money(call.usd)}
          </p>
        )}
      </div>
    </section>
  );
}
