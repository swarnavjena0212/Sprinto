"use client";

import { useState } from "react";
import type { EmailQualityScore, QualityComparison } from "@/lib/api/types";
import { formatDateTime } from "@/lib/labels";
import { cn } from "@/lib/utils";
import { Inline } from "./diff-view";
import { Segmented } from "./segmented";

// ---------------------------------------------------------------------------- rounds graph

const W = 300;
const H = 132;
const PAD = { top: 14, right: 14, bottom: 24, left: 28 };

/**
 * One draft's scores across its review rounds: a fixed number of slots (the round limit), one point
 * per scored round. Empty slots stay visible so you can see how many rounds are left.
 */
export function RoundsChart({
  scores,
  max,
  selected,
  onSelect,
}: {
  scores: EmailQualityScore[];
  max: number;
  selected: number;
  onSelect: (index: number) => void;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (max === 1 ? plotW / 2 : (i * plotW) / (max - 1));
  const y = (v: number) => PAD.top + plotH - (v / 100) * plotH;
  const pts = scores.map((s, i) => ({ i, v: s.score ?? 0, s }));
  const shown = hover ?? selected;
  const tip = pts[shown];

  return (
    <figure className="relative">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full overflow-visible"
        role="img"
        aria-label={`Scores by review round: ${pts.map((p) => `round ${p.i + 1}, ${p.v}`).join("; ") || "none yet"}`}
      >
        {[0, 50, 100].map((g) => (
          <g key={g}>
            <line
              x1={PAD.left}
              x2={W - PAD.right}
              y1={y(g)}
              y2={y(g)}
              className="stroke-black/[0.07]"
              strokeDasharray={g === 0 ? undefined : "3 4"}
            />
            <text
              x={PAD.left - 8}
              y={y(g)}
              dy="0.32em"
              textAnchor="end"
              className="fill-slate-400 text-[10px] tabular-nums"
            >
              {g}
            </text>
          </g>
        ))}
        {Array.from({ length: max }, (_, i) => (
          <text
            key={i}
            x={x(i)}
            y={H - 6}
            textAnchor="middle"
            className={cn(
              "text-[10px]",
              i === shown && i < pts.length ? "fill-slate-700 font-semibold" : "fill-slate-400",
            )}
          >
            R{i + 1}
          </text>
        ))}
        {pts.length > 1 && (
          <polyline
            points={pts.map((p) => `${x(p.i)},${y(p.v)}`).join(" ")}
            fill="none"
            stroke="url(#rounds-line)"
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        )}
        <defs>
          <linearGradient id="rounds-line" x1="0" x2="1" y1="0" y2="0">
            <stop offset="0%" stopColor="#0071e3" />
            <stop offset="100%" stopColor="#6e5ce6" />
          </linearGradient>
        </defs>
        {/* Rounds not used yet. */}
        {Array.from({ length: max - pts.length }, (_, k) => pts.length + k).map((i) => (
          <circle
            key={`empty-${i}`}
            cx={x(i)}
            cy={y(50)}
            r={4}
            className="fill-white stroke-slate-300"
            strokeDasharray="2 2"
          />
        ))}
        {pts.map((p) => (
          <g key={p.i}>
            <circle
              cx={x(p.i)}
              cy={y(p.v)}
              r={p.i === shown ? 6 : 4.5}
              className="fill-indigo-600 stroke-white transition-all"
              strokeWidth={2}
            />
            {/* Hit target bigger than the mark. */}
            <rect
              x={x(p.i) - 18}
              y={PAD.top - 6}
              width={36}
              height={plotH + 12}
              fill="transparent"
              className="cursor-pointer"
              onMouseEnter={() => setHover(p.i)}
              onMouseLeave={() => setHover(null)}
              onClick={() => onSelect(p.i)}
            >
              <title>{`Round ${p.i + 1}: ${p.v}`}</title>
            </rect>
          </g>
        ))}
      </svg>
      {tip && (
        <div
          className="pointer-events-none absolute -translate-x-1/2 -translate-y-full rounded-lg bg-slate-900 px-2 py-1 text-[11.5px] whitespace-nowrap text-white shadow-lg"
          style={{
            left: `${(x(tip.i) / W) * 100}%`,
            top: `${(y(tip.v) / H) * 100}%`,
            marginTop: -10,
          }}
        >
          Round {tip.i + 1} · <span className="font-semibold tabular-nums">{tip.v}</span>
        </div>
      )}
    </figure>
  );
}

// ---------------------------------------------------------------------------- before / changes / after

type View = "changes" | "before" | "after";

function Text({ subject, body }: { subject: string; body: string }) {
  return (
    <>
      <p className="font-semibold text-slate-900">{subject}</p>
      <p className="mt-2 whitespace-pre-wrap text-slate-700">{body}</p>
    </>
  );
}

/** What a score measured: the text before, the word-level changes, and the new draft that was sent. */
export function ComparisonPanel({
  comparison,
  round,
  scoredAt,
  beforeLabel,
}: {
  comparison: QualityComparison;
  round: number;
  scoredAt: string;
  beforeLabel: string;
}) {
  const [view, setView] = useState<View>("changes");
  const s = comparison.summary;
  return (
    <div className="mt-5 border-t border-black/[0.05] pt-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[14px] font-semibold text-slate-900">Round {round}: what changed</p>
        <Segmented
          label="Show"
          value={view}
          onChange={setView}
          options={[
            { value: "before", label: "Before" },
            { value: "changes", label: "Changes" },
            { value: "after", label: "New draft" },
          ]}
        />
      </div>
      <p className="mt-1 text-[12.5px] text-slate-500">
        {s.unchanged
          ? "Sent exactly as written — no changes."
          : `${s.changes} change${s.changes === 1 ? "" : "s"} · ${s.words_added} words added · ${s.words_removed} removed`}{" "}
        · {formatDateTime(scoredAt)}
      </p>
      <div className="mt-3 max-h-80 overflow-y-auto rounded-2xl bg-slate-50 p-4 text-[13.5px] leading-relaxed">
        {view === "before" ? (
          <>
            <p className="mb-2 text-[11.5px] font-semibold text-slate-500">{beforeLabel}</p>
            <Text {...comparison.before} />
          </>
        ) : view === "after" ? (
          <>
            <p className="mb-2 text-[11.5px] font-semibold text-slate-500">What was sent</p>
            <Text {...comparison.after} />
          </>
        ) : (
          <>
            <p className="font-semibold text-slate-900">
              <Inline ops={comparison.changes.subject} />
            </p>
            <p className="mt-2 whitespace-pre-wrap text-slate-700">
              <Inline ops={comparison.changes.body} />
            </p>
          </>
        )}
      </div>
    </div>
  );
}
