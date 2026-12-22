import { Target } from "lucide-react";

export interface PipelinePoint {
  stage: string;
  count: number;
}

const BAR_COLORS = [
  "bg-indigo-500",
  "bg-sky-500",
  "bg-emerald-500",
  "bg-amber-400",
  "bg-violet-500",
];

/**
 * Funnel built from plain divs: each stage's width is proportional to its count,
 * centred so the stack narrows like a funnel. No chart library needed.
 */
export function PipelineChart({ data }: { data: PipelinePoint[] }) {
  const max = Math.max(1, ...data.map((d) => d.count));
  const first = data[0]?.count ?? 0;
  const last = data[data.length - 1]?.count ?? 0;
  const rate = first ? Math.round((last / first) * 1000) / 10 : 0;

  return (
    <div className="space-y-4">
      <ol className="space-y-1.5">
        {data.map((d, i) => (
          <li key={d.stage} className="grid grid-cols-[1fr_auto] items-center gap-3">
            <div className="flex justify-center">
              <div
                className={`h-9 rounded-md ${BAR_COLORS[i % BAR_COLORS.length]} transition-all`}
                style={{ width: `${Math.max(12, (d.count / max) * 100)}%` }}
                title={`${d.stage}: ${d.count}`}
              />
            </div>
            <div className="w-28 leading-tight">
              <p className="text-sm font-bold tabular-nums">{d.count}</p>
              <p className="text-xs text-muted-foreground">{d.stage}</p>
            </div>
          </li>
        ))}
      </ol>
      <div className="flex items-center gap-3 rounded-xl bg-indigo-50/70 px-4 py-3">
        <span className="flex size-9 items-center justify-center rounded-lg bg-white text-indigo-600 shadow-xs">
          <Target className="size-4" />
        </span>
        <div>
          <p className="text-xs font-semibold tracking-wide text-indigo-700 uppercase">
            Discovered → draft ready
          </p>
          <p className="text-lg font-bold tabular-nums text-slate-900">{rate}%</p>
        </div>
      </div>
    </div>
  );
}
