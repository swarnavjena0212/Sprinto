"use client";

import { useState } from "react";
import { Coins } from "lucide-react";
import { COST_STEPS, money, type AiCall } from "./costs";
import { CountUp } from "./count-up";

const W = 480;
const H = 120;
const PAD = 6;

/** What the AI costs in total, growing call by call. Pointing at the line names each call. */
export function CostBox({ calls, ready }: { calls: AiCall[]; ready: boolean }) {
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
    <section
      aria-label="AI cost"
      className="wall-box relative flex flex-col overflow-hidden"
      style={{ "--tint": "#6e5ce6" } as React.CSSProperties}
    >
      <div className="px-4 pt-4">
        <h2 className="flex items-center gap-2 text-[17px] font-semibold text-slate-900">
          <Coins aria-hidden className="size-4" /> AI cost
        </h2>
        <p className="mt-1.5 text-[34px] leading-none font-semibold tracking-[-0.03em] text-slate-900 tabular-nums">
          {calls.length || ready ? <CountUp value={total} format={money} /> : "…"}
        </p>
      </div>
      <div className="relative mt-1 min-h-12 flex-1">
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
            className="pointer-events-none absolute bottom-1.5 rounded-lg bg-slate-900 px-2.5 py-1 text-[12.5px] font-medium whitespace-nowrap text-white"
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
