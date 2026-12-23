"use client";

import { useEffect, useRef, useState } from "react";
import {
  BadgeCheck,
  CalendarCheck,
  MessageCircleReply,
  PenLine,
  Radar,
  Send,
  UserRound,
  type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { CountUp } from "./count-up";

export interface FlowCounts {
  found?: number;
  checked?: number;
  people?: number;
  written?: number;
  sent?: number;
  replied?: number;
  booked?: number;
}

const STEPS: {
  key: keyof FlowCounts;
  label: string;
  icon: LucideIcon;
  from: string;
  to: string;
}[] = [
  { key: "found", label: "Found", icon: Radar, from: "#3a9bff", to: "#0060d6" },
  { key: "checked", label: "Fit checked", icon: BadgeCheck, from: "#5ad0ff", to: "#1e9ad6" },
  { key: "people", label: "Person found", icon: UserRound, from: "#cf7cf2", to: "#9a3fd0" },
  { key: "written", label: "Email written", icon: PenLine, from: "#ff7ab8", to: "#e0337f" },
  { key: "sent", label: "Sent", icon: Send, from: "#ff6f66", to: "#e0281e" },
  { key: "replied", label: "Replied", icon: MessageCircleReply, from: "#ffb547", to: "#f07800" },
  { key: "booked", label: "Meeting booked", icon: CalendarCheck, from: "#5ee08a", to: "#24a548" },
];

const HEIGHT = 106;
const HIGH = 38;
const LOW = 58;
const MIN_WIDTH = 720;

function wave(width: number) {
  const x = (i: number) => ((i + 0.5) * width) / STEPS.length;
  const y = (i: number) => (i % 2 ? LOW : HIGH);
  let d = `M 0 ${LOW} C ${x(0) / 2} ${LOW}, ${x(0) / 2} ${HIGH}, ${x(0)} ${HIGH}`;
  for (let i = 1; i < STEPS.length; i++) {
    const mid = (x(i - 1) + x(i)) / 2;
    d += ` C ${mid} ${y(i - 1)}, ${mid} ${y(i)}, ${x(i)} ${y(i)}`;
  }
  const end = STEPS.length - 1;
  return `${d} C ${(x(end) + width) / 2} ${y(end)}, ${(x(end) + width) / 2} ${LOW}, ${width} ${LOW}`;
}

/** The whole process as one glowing line. The step at work pulses; the light moves faster then. */
export function Flow({
  counts,
  active,
  busy,
}: {
  counts: FlowCounts;
  active: keyof FlowCounts | null;
  busy: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(1200);

  useEffect(() => {
    if (!box.current) return;
    const watch = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);

  const path = wave(width);
  const sparks = busy ? 12 : 6;
  const seconds = busy ? 6 : 14;

  return (
    <section
      aria-label="The process"
      className="hero-panel wall-flow shrink-0 flex flex-col justify-center px-2 pt-2 pb-3"
    >
      <div ref={box} className="relative" style={{ minWidth: MIN_WIDTH }}>
        <svg aria-hidden width={width} height={HEIGHT} className="absolute inset-x-0 top-0">
          <defs>
            <linearGradient id="wall-line" x1="0" x2="1">
              {STEPS.map((s, i) => (
                <stop key={s.key} offset={i / (STEPS.length - 1)} stopColor={s.to} />
              ))}
            </linearGradient>
          </defs>
          <path d={path} fill="none" stroke="url(#wall-line)" strokeWidth={16} opacity={0.14} />
          <path d={path} fill="none" stroke="url(#wall-line)" strokeWidth={3} opacity={0.75} />
          <g className="wall-sparks">
            {Array.from({ length: sparks }, (_, i) => (
              <g key={`${sparks}-${i}`}>
                <circle r={7} fill="#6e5ce6" opacity={0.25} />
                <circle r={3.4} fill="#fff" stroke="#0071e3" strokeWidth={1.5} />
                <animateMotion
                  dur={`${seconds}s`}
                  begin={`${(-i * seconds) / sparks}s`}
                  repeatCount="indefinite"
                  path={path}
                />
              </g>
            ))}
          </g>
        </svg>
        <ol className="relative grid grid-cols-7">
          {STEPS.map((s, i) => {
            const Icon = s.icon;
            const on = active === s.key;
            return (
              <li key={s.key} className="flex flex-col items-center text-center">
                <div className="relative" style={{ marginTop: (i % 2 ? LOW : HIGH) - 29 }}>
                  {on && <span aria-hidden className="wall-pulse" style={{ background: s.to }} />}
                  <span
                    className={cn(
                      "wall-orb flex size-[58px] items-center justify-center rounded-full text-white",
                      on && "scale-110",
                    )}
                    style={{
                      background: `radial-gradient(circle at 32% 24%, ${s.from}, ${s.to} 72%)`,
                      boxShadow: `0 12px 26px -10px ${s.to}, inset 0 1px 1px rgb(255 255 255 / .55)`,
                    }}
                  >
                    <Icon className="size-6" strokeWidth={2} aria-hidden />
                  </span>
                </div>
                <p
                  className="text-[38px] leading-none font-semibold tracking-[-0.03em] text-slate-900 tabular-nums"
                  style={{ marginTop: i % 2 ? 6 : 26 }}
                >
                  <CountUp value={counts[s.key]} />
                </p>
                <p className="mt-1.5 px-1 text-[17px] leading-tight font-semibold tracking-[-0.01em] text-slate-900">
                  {s.label}
                  {on && <span className="sr-only"> (working now)</span>}
                </p>
              </li>
            );
          })}
        </ol>
      </div>
    </section>
  );
}
