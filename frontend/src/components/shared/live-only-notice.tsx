import { Database } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import type { NavItem } from "@/lib/navigation";

/** Demo mode for AI-driven sections: explains where real results are, never shows invented ones. */
export function LiveOnlyNotice({ item }: { item: NavItem }) {
  return (
    <div className="space-y-6">
      <PageHeader title={item.label} description={item.purpose} />
      <section className="rounded-[24px] bg-white shadow-[var(--shadow-card)] p-6">
        <div className="flex size-11 items-center justify-center rounded-xl bg-indigo-100">
          <Database className="size-5 text-indigo-600" />
        </div>
        <h2 className="mt-3 text-base font-bold">Available in Live Mode</h2>
        <p className="mt-1 max-w-2xl text-sm text-slate-600">
          This section shows results produced by the AI agents from real research. Demo Mode has no
          agent output, and none is simulated here. Switch to Live Mode from the top bar to see real
          assessments and signals.
        </p>
      </section>
    </div>
  );
}
