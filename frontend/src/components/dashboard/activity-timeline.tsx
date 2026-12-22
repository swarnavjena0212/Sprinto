import Link from "next/link";
import { BadgeCheck, Radar, SearchCheck, TriangleAlert, TrendingUp, UserRound } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { SampleTag } from "@/components/shared/status-badge";
import { formatDateTime } from "@/lib/labels";
import type { ActivityEvent, ActivityType } from "@/lib/types";
import { cn } from "@/lib/utils";

const TYPE_META: Record<ActivityType, { icon: LucideIcon; className: string }> = {
  discovered: { icon: Radar, className: "bg-slate-100 text-slate-700" },
  icp_assessed: {
    icon: BadgeCheck,
    className: "bg-emerald-50 text-emerald-600",
  },
  signal_found: {
    icon: TrendingUp,
    className: "bg-indigo-50 text-indigo-600",
  },
  needs_evidence: {
    icon: TriangleAlert,
    className: "bg-amber-50 text-amber-600",
  },
  contact_found: { icon: UserRound, className: "bg-sky-50 text-sky-600" },
};

export function ActivityTimeline({ events }: { events: ActivityEvent[] }) {
  if (events.length === 0) {
    return (
      <div className="flex flex-col items-center py-8 text-center">
        <SearchCheck className="size-5 text-slate-300" />
        <p className="mt-2 text-sm text-muted-foreground">No activity yet.</p>
      </div>
    );
  }

  return (
    <ol className="relative space-y-5">
      {events.map((e, i) => {
        const meta = TYPE_META[e.type];
        const Icon = meta.icon;
        return (
          <li key={e.id} className="relative flex gap-3">
            {i < events.length - 1 && (
              <span
                aria-hidden
                className="absolute top-8 bottom-[-1.25rem] left-3.5 w-px bg-slate-200"
              />
            )}
            <span
              className={cn(
                "relative flex size-7 shrink-0 items-center justify-center rounded-full ring-4 ring-white",
                meta.className,
              )}
            >
              <Icon className="size-3.5" />
            </span>
            <div className="min-w-0 flex-1 pt-0.5">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <p className="text-sm font-medium">{e.title}</p>
                <SampleTag />
              </div>
              <p className="mt-0.5 text-sm text-muted-foreground">
                {e.description}{" "}
                {e.companyId && (
                  <Link
                    href={`/companies/${e.companyId}`}
                    className="font-medium text-indigo-700 hover:underline"
                  >
                    View
                  </Link>
                )}
              </p>
              <p className="mt-1 text-xs text-slate-500">{formatDateTime(e.timestamp)}</p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
