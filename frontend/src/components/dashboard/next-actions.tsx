import Link from "next/link";
import { ChevronRight, Mail, SearchCheck, UserRound, Users } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { NextAction } from "@/lib/data-source";
import { cn } from "@/lib/utils";

const URGENCY_STYLE: Record<NextAction["urgency"], string> = {
  High: "bg-rose-50 text-rose-700 ring-rose-600/15",
  Medium: "bg-amber-50 text-amber-800 ring-amber-600/20",
  Low: "bg-emerald-50 text-emerald-700 ring-emerald-600/15",
};

function iconFor(task: string): { icon: LucideIcon; tint: string } {
  if (task.startsWith("Review draft")) return { icon: Mail, tint: "bg-indigo-100 text-indigo-600" };
  if (task.startsWith("Decide")) return { icon: Users, tint: "bg-amber-100 text-amber-600" };
  if (task.startsWith("Check research"))
    return { icon: SearchCheck, tint: "bg-sky-100 text-sky-600" };
  return { icon: UserRound, tint: "bg-emerald-100 text-emerald-600" };
}

/** "Upcoming tasks" style list. Each row links to the company workspace. */
export function NextActions({ actions }: { actions: NextAction[] }) {
  return (
    <ul className="-mx-2 space-y-1">
      {actions.map((a) => {
        const { icon: Icon, tint } = iconFor(a.task);
        return (
          <li key={a.companyId}>
            <Link
              href={`/companies/${a.companyId}`}
              className="group flex items-center gap-3 rounded-xl px-2 py-2 transition-colors hover:bg-slate-50"
            >
              <span
                className={cn(
                  "flex size-9 shrink-0 items-center justify-center rounded-full",
                  tint,
                )}
              >
                <Icon className="size-4" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-semibold text-slate-800">
                  {a.task}
                </span>
                <span className="block truncate text-xs text-muted-foreground">{a.detail}</span>
              </span>
              <span
                className={cn(
                  "rounded-md px-2 py-0.5 text-xs font-semibold ring-1 ring-inset",
                  URGENCY_STYLE[a.urgency],
                )}
              >
                {a.urgency}
              </span>
              <ChevronRight className="size-4 text-slate-300 group-hover:text-slate-600" />
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
