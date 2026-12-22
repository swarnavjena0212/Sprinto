import { CircleCheck, CircleDashed, CircleX } from "lucide-react";
import { Progress } from "@/components/ui/progress";
import { StatusBadge } from "@/components/shared/status-badge";
import { QUALIFICATION_META } from "@/lib/labels";
import type { Company } from "@/lib/types";

export function IcpAssessment({ company }: { company: Company }) {
  const { score, status, reasons } = company.icp;
  const meta = QUALIFICATION_META[status];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <div>
          <p className="text-xs text-muted-foreground">ICP score (illustrative)</p>
          <p className="text-3xl font-semibold tracking-tight tabular-nums">
            {score ?? "—"}
            {score !== null && (
              <span className="text-base font-normal text-muted-foreground">/100</span>
            )}
          </p>
        </div>
        <div className="min-w-40 flex-1">
          <Progress value={score ?? 0} className="h-1.5" aria-label="ICP score" />
        </div>
        <div>
          <p className="mb-1 text-xs text-muted-foreground">Qualification status</p>
          <StatusBadge label={meta.label} tone={meta.tone} />
        </div>
      </div>

      <div>
        <p className="mb-2 text-xs font-medium text-muted-foreground">
          Reasons, by rubric criterion
        </p>
        <ul className="divide-y rounded-lg border">
          {reasons.map((r) => {
            const Icon = r.met === true ? CircleCheck : r.met === false ? CircleX : CircleDashed;
            const color =
              r.met === true
                ? "text-emerald-600"
                : r.met === false
                  ? "text-rose-500"
                  : "text-slate-500";
            return (
              <li key={r.criterion} className="flex gap-3 px-3.5 py-2.5">
                <Icon className={`mt-0.5 size-4 shrink-0 ${color}`} />
                <div className="min-w-0">
                  <p className="text-sm font-medium">{r.criterion}</p>
                  <p className="text-sm text-muted-foreground">{r.note}</p>
                </div>
                <span className="ml-auto shrink-0 text-xs text-muted-foreground">
                  {r.met === true ? "Met" : r.met === false ? "Not met" : "Unresolved"}
                </span>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
