"use client";

import Link from "next/link";
import { plain, plainQuote } from "@/lib/plain";
import { useState } from "react";
import { ArrowLeft, ExternalLink, FileSearch, Gauge, History } from "lucide-react";
import { CompanyLogo } from "@/components/shared/company-logo";
import { SectionCard } from "@/components/shared/section-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { api } from "@/lib/api/endpoints";
import type { ApiCompanyDetail as Company } from "@/lib/api/types";
import { FUNDING_LABEL, WORKFLOW_META } from "@/lib/api/labels";
import { useApi } from "@/lib/api/use-api";
import { formatDateTime } from "@/lib/labels";
import { PillTabs } from "@/components/shared/pill-tabs";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent } from "@/components/ui/tabs";
import { nextStep, type CompanyStep, type CompanyTab } from "@/lib/company-step";
import { EmptyState, ErrorState, LoadingState } from "./api-states";
import { IcpPanel } from "./icp-panel";
import { LiveResearch } from "./live-research";
import { OutreachPanel } from "@/components/outreach/outreach-panel";
import { ContactPanel } from "./contact-panel";
import { SignalPanel } from "./signal-panel";

const EVIDENCE_KIND = {
  observed_fact: { label: "Observed", tone: "positive" },
  rule_inference: { label: "Rule-based inference", tone: "info" },
  ai_inference: { label: "AI inference", tone: "warning" },
} as const;

const SOURCE_LABEL = {
  manual_submission: "Pasted on Discovery",
  csv_upload: "CSV upload",
  api: "Created via API",
  rss_feed: "RSS feed",
} as const;

const TABS: { value: CompanyTab; label: string }[] = [
  { value: "research", label: "Research" },
  { value: "fit", label: "Fit" },
  { value: "signals", label: "Signals" },
  { value: "contacts", label: "Contacts" },
  { value: "email", label: "Email" },
  { value: "details", label: "All details" },
];

export function LiveCompanyDetail({ id }: { id: string }) {
  const company = useApi(`company:${id}`, (s) => api.getCompany(id, s));
  const [version, setVersion] = useState(0);
  const [draftKey, setDraftKey] = useState("");
  const [picked, setPicked] = useState<CompanyTab | null>(null);
  const assessments = useApi(`assessments-exist:${id}:${version}`, (s) =>
    api.listAssessments(id, s),
  );
  const drafts = useApi(`company-step-drafts:${id}:${draftKey}`, (s) => api.companyDrafts(id, s));
  const eligible = useApi(`company-step-contact:${id}:${version}`, (s) => api.outreachEligible(s));
  const changed = () => {
    setVersion((v) => v + 1);
    company.reload();
  };

  if (company.status === "loading") return <LoadingState label="Loading company…" />;
  if (company.status === "error") {
    return (
      <div className="space-y-4">
        <BackLink />
        <ErrorState
          error={company.error}
          onRetry={company.error.status === 404 ? undefined : company.reload}
        />
      </div>
    );
  }

  const c = company.data;
  const status = WORKFLOW_META[c.workflow_status];
  const assessed = assessments.status === "success" && assessments.data.length > 0;
  // The tabs work without the suggestion, so a failed lookup only hides the "Next step" card.
  const step =
    assessments.status === "success" && drafts.status === "success" && eligible.status === "success"
      ? nextStep(
          c,
          assessments.data,
          drafts.data.items,
          eligible.data.some((e) => e.company_id === id),
        )
      : null;
  const tab = picked ?? step?.tab ?? "research";

  return (
    <div className="space-y-6">
      <div className="space-y-3">
        <BackLink />
        <div className="flex items-center gap-4">
          <CompanyLogo id={c.domain} name={c.name} size="lg" />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-[28px] leading-tight font-bold tracking-tight">{c.name}</h1>
              <StatusBadge label={status.label} tone={status.tone} />
            </div>
            <a
              href={c.website_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-[15px] break-all text-indigo-600 hover:underline"
            >
              {c.domain} <ExternalLink className="size-3.5" />
            </a>
          </div>
        </div>
        {c.description && (
          <p className="line-clamp-2 max-w-3xl text-[16px] leading-relaxed text-slate-700">
            {c.description}
          </p>
        )}
      </div>

      {step && <NextStep step={step} current={tab} onOpen={() => setPicked(step.tab)} />}

      <Tabs value={tab} onValueChange={(v) => setPicked(v as CompanyTab)} className="gap-5">
        <PillTabs items={TABS} />
        <Panel value="research">
          <LiveResearch id={id} onFinished={company.reload} />
        </Panel>
        <Panel value="fit">
          <IcpPanel
            companyId={id}
            researched={c.research_status === "complete" || c.research_status === "incomplete"}
            onChanged={changed}
          />
        </Panel>
        <Panel value="signals">
          <SignalPanel companyId={id} assessed={assessed} onChanged={changed} />
        </Panel>
        <Panel value="contacts">
          <ContactPanel companyId={id} assessed={assessed} onChanged={changed} />
        </Panel>
        <Panel value="email">
          <OutreachPanel companyId={id} onRunChange={setDraftKey} />
        </Panel>
        <Panel value="details">
          <div className="space-y-6">
            <CompanyFacts c={c} />
            <ResearchPanel id={id} version={`${c.updated_at}:${version}`} />
          </div>
        </Panel>
      </Tabs>
    </div>
  );
}

/** Stays mounted while hidden, so a running job keeps updating and typed text is not lost. */
function Panel({ value, children }: { value: CompanyTab; children: React.ReactNode }) {
  return (
    <TabsContent value={value} forceMount className="min-w-0 data-[state=inactive]:hidden">
      {children}
    </TabsContent>
  );
}

function NextStep({
  step,
  current,
  onOpen,
}: {
  step: CompanyStep;
  current: CompanyTab;
  onOpen: () => void;
}) {
  return (
    <div className="flex flex-col gap-4 rounded-[24px] bg-white p-6 shadow-[var(--shadow-card)] sm:flex-row sm:items-center sm:justify-between">
      <div>
        {step.title && <p className="text-[14px] font-semibold text-indigo-700">Next step</p>}
        <p className="text-[20px] leading-snug font-semibold text-slate-900">
          {step.title ?? "Nothing to do here"}
        </p>
        <p className="mt-0.5 text-[15px] text-slate-600">{step.hint}</p>
      </div>
      {step.link ? (
        <Button asChild size="lg" variant={step.title ? "default" : "outline"} className="shrink-0">
          <Link href={step.link.href}>{step.link.label}</Link>
        </Button>
      ) : (
        step.title &&
        current !== step.tab && (
          <Button size="lg" onClick={onOpen} className="shrink-0">
            Go to this step
          </Button>
        )
      )}
    </div>
  );
}

function CompanyFacts({ c }: { c: Company }) {
  const facts: [string, string | null][] = [
    ["Product", c.product_or_service],
    ["Industry", c.industry],
    ["Business model", c.business_model],
    ["Target customers", c.target_customers],
    ["Market", c.geographic_market],
    ["Company size", c.company_size],
    ["Funding", c.funding_stage ? FUNDING_LABEL[c.funding_stage] : null],
    ["Added", formatDateTime(c.discovered_at)],
    ["Last researched", c.last_researched_at ? formatDateTime(c.last_researched_at) : null],
    ["Added by", c.discovery_sources.map((s) => SOURCE_LABEL[s.source_type]).join(", ") || null],
  ];
  const known = facts.filter(([, value]) => value);
  const missing = facts.filter(([, value]) => !value).map(([label]) => label.toLowerCase());
  return (
    <SectionCard title="About this company">
      <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
        {known.map(([label, value]) => (
          <div key={label} className="min-w-0">
            <dt className="text-[13.5px] text-slate-600">{label}</dt>
            <dd className="mt-0.5 text-[15.5px] font-medium break-words text-slate-900">{value}</dd>
          </div>
        ))}
      </dl>
      {missing.length > 0 && (
        <p className="mt-4 text-[14px] text-slate-600">Not found yet: {missing.join(", ")}.</p>
      )}
    </SectionCard>
  );
}

function ResearchPanel({ id, version }: { id: string; version: string }) {
  // Re-read evidence whenever the company record changes (e.g. a research run finished).
  const evidence = useApi(`evidence:${id}:${version}`, (s) => api.getEvidence(id, s));
  const decisions = useApi(`decisions:${id}:${version}`, (s) => api.getDecisions(id, s));

  return (
    <>
      <SectionCard className="min-w-0" title={<Heading icon={FileSearch} text="All evidence" />}>
        {evidence.status === "loading" && <LoadingState />}
        {evidence.status === "error" && (
          <ErrorState error={evidence.error} onRetry={evidence.reload} />
        )}
        {evidence.status === "success" &&
          (evidence.data.length === 0 ? (
            <EmptyState title="No evidence collected">
              Evidence is saved when website research retrieves the company&apos;s pages.
            </EmptyState>
          ) : (
            <ul className="grid max-h-[32rem] gap-3 overflow-y-auto pr-1 text-sm md:grid-cols-2">
              {evidence.data.map((e) => (
                <li key={e.id} className="rounded-lg border bg-white px-3 py-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <StatusBadge
                      label={EVIDENCE_KIND[e.kind].label}
                      tone={EVIDENCE_KIND[e.kind].tone}
                    />
                    <span className="text-[11px] font-semibold text-slate-500 uppercase">
                      {e.category.replaceAll("_", " ")}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-800">“{plainQuote(e.excerpt)}”</p>
                  <a
                    href={e.source_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="mt-1 block truncate text-xs text-indigo-600 hover:underline"
                  >
                    {e.page_title ?? e.source_url}
                  </a>
                  <p className="text-[11px] text-slate-500">
                    Collected {formatDateTime(e.collected_at)}
                    {e.reliability_notes ? ` · ${plain(e.reliability_notes)}` : ""}
                  </p>
                </li>
              ))}
            </ul>
          ))}
      </SectionCard>

      <SectionCard className="min-w-0" title={<Heading icon={History} text="Decisions" />}>
        {decisions.status === "loading" && <LoadingState />}
        {decisions.status === "error" && (
          <ErrorState error={decisions.error} onRetry={decisions.reload} />
        )}
        {decisions.status === "success" &&
          (decisions.data.length === 0 ? (
            <EmptyState title="No decisions recorded">
              Your accept and reject decisions will appear here.
            </EmptyState>
          ) : (
            <ol className="space-y-2 text-sm">
              {decisions.data.map((d) => (
                <li key={d.id} className="rounded-lg bg-slate-50 px-3 py-2">
                  <span className="font-semibold">{d.decision_type.replaceAll("_", " ")}</span> by{" "}
                  {d.reviewer} · {formatDateTime(d.decided_at)}
                  {d.new_status && (
                    <span className="text-muted-foreground">
                      {" "}
                      ({d.previous_status} → {d.new_status})
                    </span>
                  )}
                  {d.qualification_status && (
                    <span className="text-muted-foreground">
                      {" "}
                      · ICP verdict: {d.qualification_status.replaceAll("_", " ")}
                    </span>
                  )}
                  {d.signal_status && (
                    <span className="text-muted-foreground">
                      {" "}
                      · signal: {d.signal_status.replaceAll("_", " ")}
                    </span>
                  )}
                  {d.comments && <p className="text-muted-foreground">{d.comments}</p>}
                </li>
              ))}
            </ol>
          ))}
      </SectionCard>
    </>
  );
}

function Heading({ icon: Icon, text }: { icon: typeof Gauge; text: string }) {
  return (
    <span className="flex items-center gap-2">
      <Icon className="size-4 text-indigo-600" /> {text}
    </span>
  );
}

function BackLink() {
  return (
    <Link
      href="/"
      className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-slate-900"
    >
      <ArrowLeft className="size-3.5" /> Home
    </Link>
  );
}
