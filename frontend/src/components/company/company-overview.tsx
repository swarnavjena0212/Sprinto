import { formatDate } from "@/lib/labels";
import type { Company } from "@/lib/types";

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm font-medium text-slate-800">{children}</dd>
    </div>
  );
}

export function CompanyOverview({ company }: { company: Company }) {
  return (
    <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      <Field label="Company name">{company.name}</Field>
      <Field label="Website">
        <span className="font-mono text-[13px] break-all">{company.website}</span>
        <span className="ml-1.5 text-xs font-normal text-muted-foreground">(sample domain)</span>
      </Field>
      <Field label="Industry">{company.industry}</Field>
      <Field label="Funding stage">{company.fundingStage}</Field>
      <div className="sm:col-span-2">
        <Field label="Business model">{company.businessModel}</Field>
      </div>
      <Field label="Headquarters">{company.headquarters}</Field>
      <Field label="Discovered">
        {formatDate(company.discoveredAt)} · {company.discoveredVia}
      </Field>
    </dl>
  );
}
