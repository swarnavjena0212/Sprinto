import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { BuyingSignals } from "@/components/company/buying-signals";
import { CompanyOverview } from "@/components/company/company-overview";
import { EvidenceList } from "@/components/company/evidence-list";
import { IcpAssessment } from "@/components/company/icp-assessment";
import { RecommendedAction, SuggestedContactCard } from "@/components/company/recommended-action";
import { CompanyLogo } from "@/components/shared/company-logo";
import { SectionCard } from "@/components/shared/section-card";
import { SampleTag, StatusBadge } from "@/components/shared/status-badge";
import { LiveCompanyDetail } from "@/components/live/live-company-detail";
import { getCompany } from "@/lib/data-source";
import { INTENT_META, QUALIFICATION_META } from "@/lib/labels";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Reads the route param, so it must render inside <Suspense> (see page.tsx). */
export async function CompanyWorkspace({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  // Backend records use UUIDs; sample companies use readable slugs. Never mixed.
  if (UUID_RE.test(id)) return <LiveCompanyDetail id={id} />;
  const company = getCompany(id);
  if (!company) notFound();

  const icp = QUALIFICATION_META[company.icp.status];
  const intent = INTENT_META[company.intent];

  return (
    <div className="space-y-6">
      <div className="space-y-3">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-slate-900"
        >
          <ArrowLeft className="size-3.5" /> Home
        </Link>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-3">
            <CompanyLogo id={company.id} name={company.name} size="lg" />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-2xl font-semibold tracking-tight">{company.name}</h1>
                <SampleTag label="Sample data" />
              </div>
              <p className="text-sm text-muted-foreground">
                {company.industry} · {company.fundingStage} · {company.domain}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            ICP fit <StatusBadge label={icp.label} tone={icp.tone} />
            <span className="ml-2">Buying intent</span>
            <StatusBadge label={intent.label} tone={intent.tone} />
          </div>
        </div>
      </div>

      <div className="rounded-2xl bg-amber-500/[0.08] px-4 py-2.5 text-sm text-amber-900">
        Everything on this page is illustrative sample data. No research has been run and no AI
        agent produced these results.
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="min-w-0 space-y-6 xl:col-span-2">
          <SectionCard title="Company overview">
            <CompanyOverview company={company} />
          </SectionCard>
          <SectionCard
            title="ICP assessment"
            description="Checked against the Stage 1 rubric (Series A–C, B2B software) and the Stage 2 ICP rubric (compliance and enterprise signals)."
          >
            <IcpAssessment company={company} />
          </SectionCard>
          <SectionCard
            title="Buying signals"
            description="Signs that certification is urgent for this company now."
          >
            <BuyingSignals signals={company.signals} />
          </SectionCard>
          <SectionCard
            title="Evidence"
            description="Every claim above should trace back to one of these excerpts."
          >
            <EvidenceList evidence={company.evidence} />
          </SectionCard>
        </div>

        <div className="min-w-0 space-y-6">
          <SectionCard title="Recommended action">
            <RecommendedAction company={company} />
          </SectionCard>
          <SectionCard
            title="Suggested contact"
            description="POC hierarchy: Compliance / Security → CTO → CEO."
          >
            <SuggestedContactCard company={company} />
          </SectionCard>
        </div>
      </div>
    </div>
  );
}
