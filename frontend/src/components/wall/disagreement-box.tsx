import { Scale } from "lucide-react";
import type { PipelineRun, RunTop } from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { Box } from "./box-title";
import { CountUp } from "./count-up";

const MAX = 10;
const R = 50;
const HALF = Math.PI * R;

/** Out of 10. Sent without a change means no disagreement; not sent and not changed means not known yet. */
const scoreOf = (t: RunTop) => t.disagreement ?? (t.draft_status === "sent" ? 0 : null);

const meaning = (score: number) =>
  score === 0
    ? "Sent as written"
    : score <= 3
      ? "Small changes"
      : score <= 6
        ? "Medium changes"
        : "Big changes";

const color = (score: number) => (score <= 3 ? "#24a548" : score <= 6 ? "#f07800" : "#e0281e");

/** How far your version is from the agent's draft. */
export function DisagreementBox({ run }: { run: PipelineRun | null | undefined }) {
  const rows = (run?.top ?? []).filter((t) => t.draft_id).map((t) => ({ t, score: scoreOf(t) }));
  const known = rows.flatMap((r) => (r.score === null ? [] : [r.score]));
  const mean = known.length ? known.reduce((a, b) => a + b, 0) / known.length : undefined;
  return (
    <Box
      title="Disagreement score"
      icon={Scale}
      glyph="glyph-orange"
      tint="#f07800"
      face={<Dial mean={mean} />}
    >
      <ul className="space-y-5">
        {rows.map(({ t, score }) => (
          <li key={t.company_id}>
            <p className="flex justify-between gap-2 text-[17px] font-medium text-slate-900">
              <span className="truncate">{t.name}</span>
              <span className="shrink-0 tabular-nums">
                {score === null ? "Not changed yet" : `${meaning(score)} · ${score}/10`}
              </span>
            </p>
            <span aria-hidden className="mt-2 flex gap-1">
              {Array.from({ length: MAX }, (_, i) => (
                <span
                  key={i}
                  className={cn(
                    "h-3 flex-1 rounded-full bg-slate-200 transition-colors duration-500",
                  )}
                  style={score !== null && i < score ? { background: color(score) } : undefined}
                />
              ))}
            </span>
          </li>
        ))}
      </ul>
    </Box>
  );
}

function Dial({ mean }: { mean: number | undefined }) {
  return (
    <div className="relative w-[210px] max-w-full">
      <svg aria-hidden viewBox="0 0 124 70" className="block w-full">
        <defs>
          <linearGradient id="wall-dial" x1="0" x2="1">
            <stop offset="0" stopColor="#34c759" />
            <stop offset=".5" stopColor="#ff9f0a" />
            <stop offset="1" stopColor="#ff3b30" />
          </linearGradient>
        </defs>
        <path
          d={`M 12 62 A ${R} ${R} 0 0 1 112 62`}
          fill="none"
          stroke="url(#wall-dial)"
          strokeWidth={13}
          strokeLinecap="round"
          opacity={mean === undefined ? 0.25 : 0.28}
        />
        {mean !== undefined && (
          <>
            <path
              d={`M 12 62 A ${R} ${R} 0 0 1 112 62`}
              fill="none"
              stroke="url(#wall-dial)"
              strokeWidth={13}
              strokeLinecap="round"
              strokeDasharray={`${HALF} ${HALF}`}
              strokeDashoffset={HALF * (1 - mean / MAX)}
              className="wall-ring"
            />
          </>
        )}
      </svg>
      <p className="-mt-14 text-center text-[52px] leading-none font-semibold tracking-[-0.03em] text-slate-900 tabular-nums">
        <CountUp value={mean} format={(n) => String(Math.round(n * 10) / 10)} />
        <span className="text-[18px] font-medium tracking-normal text-slate-600"> /10</span>
      </p>
    </div>
  );
}
