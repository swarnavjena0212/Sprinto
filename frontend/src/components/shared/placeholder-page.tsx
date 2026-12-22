import Link from "next/link";
import { ArrowRight, CircleDashed } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/shared/page-header";
import type { NavItem } from "@/lib/navigation";

/** Honest placeholder for sections that arrive in later roadmap phases. */
export function PlaceholderPage({ item }: { item: NavItem }) {
  const Icon = item.icon;
  return (
    <div className="space-y-6">
      <PageHeader
        title={item.label}
        eyebrow={
          <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
            <CircleDashed className="size-3" /> Planned · Roadmap phase {item.phase}
          </span>
        }
        description={item.purpose}
      />

      <div className="grid gap-6 lg:grid-cols-3">
        <section className="rounded-[24px] bg-white p-6 shadow-[var(--shadow-card)] lg:col-span-2">
          <div className="flex size-12 items-center justify-center rounded-2xl bg-indigo-100">
            <Icon className="size-5 text-indigo-600" />
          </div>
          <h2 className="mt-4 text-sm font-semibold">What this section will show</h2>
          <ul className="mt-3 space-y-2">
            {item.willShow.map((line) => (
              <li key={line} className="flex gap-2 text-sm text-slate-700">
                <span className="mt-2 size-1 shrink-0 rounded-full bg-slate-400" />
                {line}
              </li>
            ))}
          </ul>
        </section>

        <section className="rounded-[22px] bg-black/[0.03] p-6">
          <h2 className="text-sm font-semibold">Not built yet</h2>
          <Button asChild variant="outline" size="sm" className="mt-4">
            <Link href="/">
              Back to Home <ArrowRight />
            </Link>
          </Button>
        </section>
      </div>
    </div>
  );
}
