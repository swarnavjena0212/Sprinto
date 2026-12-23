import { BadgeCheck, Flame, MailCheck, Radar, UserRound } from "lucide-react";
import { ActivityTimeline } from "@/components/dashboard/activity-timeline";
import { CompanyTable } from "@/components/dashboard/company-table";
import { MetricCard } from "@/components/dashboard/metric-card";
import { NextActions } from "@/components/dashboard/next-actions";
import { PipelineChart } from "@/components/dashboard/pipeline-chart";
import { SourceDonut } from "@/components/dashboard/source-donut";
import { TableLegend } from "@/components/dashboard/table-legend";
import { TopProspects } from "@/components/dashboard/top-prospects";
import { WelcomeSection } from "@/components/dashboard/welcome-section";
import { WorkflowStages } from "@/components/dashboard/workflow-stages";
import { LiveCommandCentre } from "@/components/live/live-command-centre";
import { ModeView } from "@/components/live/mode-view";
import { SectionCard } from "@/components/shared/section-card";
import { SampleTag } from "@/components/shared/status-badge";
import { OpenWallButton } from "@/components/wall/open-wall-button";
import {
  getActivity,
  getCompanies,
  getNextActions,
  getOverviewMetrics,
  getSourceBreakdown,
  getWorkflowStages,
} from "@/lib/data-source";
import { priorityScore } from "@/lib/priority";

export const metadata = { title: "Home" };

/**
 * Live mode shows backend records only; demo mode shows the Part 2 sample
 * dashboard. ModeView renders exactly one of them.
 */
export default function CommandCentrePage() {
  return (
    <ModeView
      live={
        <div className="relative">
          {/* Sits in the free corner of the greeting; above it on a phone. */}
          <div className="mb-4 sm:absolute sm:z-10 sm:top-8 sm:right-10 sm:mb-0">
            <OpenWallButton />
          </div>
          <LiveCommandCentre />
        </div>
      }
      demo={<DemoCommandCentre />}
    />
  );
}

function DemoCommandCentre() {
  const companies = getCompanies();
  const metrics = getOverviewMetrics();
  const topProspects = companies
    .filter((c) => c.icp.status === "qualified")
    .sort((a, b) => priorityScore(b) - priorityScore(a))
    .slice(0, 3);

  // Each stage is a subset of the one before, so the funnel always narrows.
  const researched = companies.filter((c) => c.researchStatus === "complete");
  const qualified = researched.filter((c) => c.icp.status === "qualified");
  const withEmail = qualified.filter((c) => c.contact?.email);
  const drafted = withEmail.filter((c) => c.hasDraftAwaitingApproval);
  const pipeline = [
    { stage: "Discovered", count: companies.length },
    { stage: "Researched", count: researched.length },
    { stage: "Qualified", count: qualified.length },
    { stage: "Contact email found", count: withEmail.length },
    { stage: "Draft ready", count: drafted.length },
  ];

  return (
    <div className="space-y-6">
      <WelcomeSection
        summary={{
          contact: companies.filter((c) => c.recommendedAction === "contact").length,
          review: companies.filter((c) => c.recommendedAction === "human_review").length,
          drafts: metrics.draftsAwaitingApproval,
          rejected: companies.filter((c) => c.recommendedAction === "reject").length,
        }}
      />

      <section aria-label="Overview metrics" className="space-y-3">
        <div className="flex items-center gap-2">
          <h2 className="text-[15px] font-semibold">Overview</h2>
          <SampleTag />
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-5">
          <MetricCard
            color="indigo"
            label="Companies Discovered"
            value={metrics.discovered}
            hint="Added to the workspace this week"
            icon={Radar}
          />
          <MetricCard
            color="sky"
            label="Qualified"
            value={metrics.qualified}
            total={metrics.discovered}
            hint="Match Sprinto's ideal customer"
            icon={BadgeCheck}
          />
          <MetricCard
            color="emerald"
            label="High Intent"
            value={metrics.highIntent}
            total={metrics.discovered}
            hint="Certification looks urgent for them"
            icon={Flame}
          />
          <MetricCard
            color="violet"
            label="Contacts Identified"
            value={metrics.contacts}
            total={metrics.discovered}
            hint="Right person found to reach out to"
            icon={UserRound}
          />
          <MetricCard
            color="rose"
            label="Drafts to Approve"
            value={metrics.draftsAwaitingApproval}
            total={metrics.contacts}
            hint="Waiting for you — never sent automatically"
            icon={MailCheck}
          />
        </div>
      </section>

      <section aria-label="Top prospects" className="space-y-3">
        <div className="flex items-center gap-2">
          <h2 className="text-[15px] font-semibold">Top prospects this week</h2>
          <SampleTag />
        </div>
        <TopProspects companies={topProspects} />
      </section>

      <div>
        <SectionCard
          id="priority-companies"
          className="min-w-0 scroll-mt-20"
          title={
            <>
              Priority companies <SampleTag />
            </>
          }
          description="Sorted so the best opportunities come first. Click any row to see the evidence."
        >
          <TableLegend />
          <CompanyTable companies={companies} />
        </SectionCard>
      </div>

      <div className="grid gap-6 lg:grid-cols-2 xl:grid-cols-3">
        <SectionCard
          className="min-w-0"
          title={
            <>
              Lead funnel <SampleTag />
            </>
          }
          description="How far sample companies have progressed."
        >
          <PipelineChart data={pipeline} />
        </SectionCard>
        <SectionCard
          className="min-w-0"
          title={
            <>
              Discovery sources <SampleTag />
            </>
          }
          description="Where companies entered the workspace."
        >
          <SourceDonut data={getSourceBreakdown()} />
        </SectionCard>

        <SectionCard
          className="min-w-0"
          title={
            <>
              Up next <SampleTag />
            </>
          }
          description="Suggested from each company's state. Nothing happens until you act."
        >
          <NextActions actions={getNextActions().slice(0, 5)} />
        </SectionCard>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <SectionCard
          className="min-w-0"
          title={
            <>
              Recent activity <SampleTag label="Sample activity" />
            </>
          }
          description="Illustrative events until backend workflows run."
        >
          <ActivityTimeline events={getActivity()} />
        </SectionCard>

        <SectionCard
          className="min-w-0 xl:col-span-2"
          title="Lead lifecycle"
          description="The planned workflow from the Components Map and the case study. These stages are not running yet — each is built in the roadmap phase shown."
        >
          <WorkflowStages stages={getWorkflowStages()} />
        </SectionCard>
      </div>
    </div>
  );
}
