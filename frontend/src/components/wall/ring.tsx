import { cn } from "@/lib/utils";

const R = 28;
const ROUND = 2 * Math.PI * R;

/** A score out of 100 as a ring that fills up. */
export function ScoreRing({ score, big }: { score: number | null; big?: boolean }) {
  return (
    <span
      className={cn(
        "relative flex shrink-0 items-center justify-center",
        big ? "size-[116px] text-[38px]" : "size-[58px] text-[20px]",
      )}
    >
      <svg aria-hidden viewBox="0 0 66 66" className="absolute inset-0 -rotate-90">
        <defs>
          <linearGradient id="wall-ring" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="var(--brand-a)" />
            <stop offset=".6" stopColor="var(--brand-b)" />
            <stop offset="1" stopColor="var(--brand-c)" />
          </linearGradient>
        </defs>
        <circle cx={33} cy={33} r={R} fill="none" stroke="#e8e8f3" strokeWidth={7} />
        <circle
          cx={33}
          cy={33}
          r={R}
          fill="none"
          stroke="url(#wall-ring)"
          strokeWidth={7}
          strokeLinecap="round"
          strokeDasharray={ROUND}
          strokeDashoffset={ROUND * (1 - (score ?? 0) / 100)}
          className="wall-ring"
        />
      </svg>
      <span className="font-bold tracking-[-0.03em] text-slate-900 tabular-nums">
        {score ?? "–"}
        <span className="sr-only"> out of 100</span>
      </span>
    </span>
  );
}
