import Link from "next/link";
import { ArrowUpRight, UserRound } from "lucide-react";
import { CompanyLogo } from "@/components/shared/company-logo";
import { StatusBadge } from "@/components/shared/status-badge";
import { INTENT_META } from "@/lib/labels";
import type { Company } from "@/lib/types";

/** Card per top prospect: who they are, why now (first signal), and who to contact. */
export function TopProspects({ companies }: { companies: Company[] }) {
  return (
    <div className="grid gap-4 md:grid-cols-3">
      {companies.map((c) => {
        const intent = INTENT_META[c.intent];
        const why = c.signals[0]?.description ?? c.actionRationale;
        return (
          <Link
            key={c.id}
            href={`/companies/${c.id}`}
            className="lift group flex flex-col rounded-[24px] bg-white p-5 shadow-[var(--shadow-card)] hover:border-indigo-200 hover:shadow-[0_8px_24px_rgba(79,70,229,0.12)]"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-xs text-muted-foreground">{c.industry}</p>
                <p className="mt-0.5 truncate text-base font-bold text-slate-900">{c.name}</p>
                <p className="mt-0.5 text-sm font-semibold text-indigo-600">
                  {c.fundingStage} · ICP {c.icp.score ?? "—"}
                </p>
              </div>
              <CompanyLogo id={c.id} name={c.name} />
            </div>
            <p className="mt-3 line-clamp-3 flex-1 text-xs leading-relaxed text-slate-700">{why}</p>
            <div className="mt-4 flex items-center justify-between gap-2">
              <StatusBadge label={`${intent.label} intent`} tone={intent.tone} />
              <span className="flex min-w-0 items-center gap-1 text-xs text-muted-foreground">
                <UserRound className="size-3.5 shrink-0" />
                <span className="truncate">{c.contact?.title ?? "No contact yet"}</span>
              </span>
            </div>
            <span className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 group-hover:underline">
              View evidence <ArrowUpRight className="size-3.5" />
            </span>
          </Link>
        );
      })}
    </div>
  );
}
