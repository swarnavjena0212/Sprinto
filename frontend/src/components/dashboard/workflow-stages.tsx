import { ArrowRight, BadgeCheck, FileSearch, Mail, Radar, TrendingUp, Users } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { WorkflowStage } from "@/lib/types";
import { cn } from "@/lib/utils";

const STAGE_STYLE: Record<string, { icon: LucideIcon; tint: string }> = {
  discovery: { icon: Radar, tint: "bg-indigo-100 text-indigo-600" },
  qualification: { icon: BadgeCheck, tint: "bg-emerald-100 text-emerald-600" },
  research: { icon: FileSearch, tint: "bg-sky-100 text-sky-600" },
  signals: { icon: TrendingUp, tint: "bg-amber-100 text-amber-600" },
  contacts: { icon: Users, tint: "bg-violet-100 text-violet-600" },
  outreach: { icon: Mail, tint: "bg-rose-100 text-rose-600" },
};

/**
 * The planned pipeline as a lifecycle strip. Deliberately labelled "planned" —
 * nothing here is running yet.
 */
export function WorkflowStages({ stages }: { stages: WorkflowStage[] }) {
  return (
    <ol className="grid grid-cols-2 gap-x-3 gap-y-6 sm:grid-cols-3">
      {stages.map((s, i) => {
        const style = STAGE_STYLE[s.id] ?? STAGE_STYLE.discovery;
        const Icon = style.icon;
        return (
          <li key={s.id} className="relative flex flex-col items-center text-center">
            {/* Arrow to the next step, except at the end of each 3-step row */}
            {(i + 1) % 3 !== 0 && (
              <ArrowRight
                aria-hidden
                className="absolute top-5 -right-3 hidden size-4 text-slate-400 sm:block"
              />
            )}
            <span
              className={cn("flex size-12 items-center justify-center rounded-2xl", style.tint)}
            >
              <Icon className="size-5" />
            </span>
            <p className="mt-2.5 text-xs font-bold tracking-wide text-slate-900 uppercase">
              {i + 1}. {s.name}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{s.description}</p>
            <span className="mt-2 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
              Planned · Phase {s.phase}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
