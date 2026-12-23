"use client";

import { Users as UsersHeroIcon } from "lucide-react";
import { LiveHero } from "@/components/shared/live-hero";
import Link from "next/link";
import { MailCheck, Building2, UserCheck, Users } from "lucide-react";
import { SectionCard } from "@/components/shared/section-card";
import { StatTile } from "@/components/shared/stat-tile";
import { CompanyLogo } from "@/components/shared/company-logo";
import { StatusBadge } from "@/components/shared/status-badge";
import { api } from "@/lib/api/endpoints";
import type { ContactsOverview, ContactsOverviewItem, OutreachStatus } from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import { EmptyState, ErrorState, LoadingState } from "./api-states";

export function useContactsOverview() {
  return useApi("contacts-overview", (s) => api.contactsOverview(s));
}

export function ContactMetrics({ data }: { data: ContactsOverview }) {
  const tiles = [
    {
      label: "Contacts discovered",
      value: data.contacts_discovered,
      icon: Users,
      tone: "blue" as const,
    },
    {
      label: "Companies with contacts",
      value: data.companies_with_contacts,
      icon: Building2,
      tone: "cyan" as const,
    },
    {
      label: "Verified emails",
      value: data.verified_emails,
      icon: MailCheck,
      tone: "green" as const,
    },
    {
      label: "Contacts requiring review",
      value: data.contacts_requiring_review,
      icon: UserCheck,
      tone: "orange" as const,
    },
  ];
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {tiles.map((t) => (
        <StatTile key={t.label} label={t.label} value={t.value} icon={t.icon} tone={t.tone} />
      ))}
    </div>
  );
}

/** Where the first email to this person stands. */
function EmailStatus({ status }: { status: OutreachStatus | null | undefined }) {
  if (status === "sent") return <StatusBadge label="Email sent" tone="positive" />;
  if (status === "failed") return <StatusBadge label="Email not sent" tone="negative" />;
  if (status === "rejected") return <StatusBadge label="Email rejected" tone="neutral" />;
  if (status) return <StatusBadge label="Email ready for you to check" tone="info" />;
  return <StatusBadge label="No email yet" tone="neutral" />;
}

/** One line per company: the person and their email. Companies with nobody to email come last. */
function CompanyContacts({
  items,
  emails,
}: {
  items: ContactsOverviewItem[];
  emails: Map<string, OutreachStatus | null>;
}) {
  const found = items.filter((c) => c.recommended_contact);
  const missing = items.filter((c) => !c.recommended_contact);
  return (
    <div className="overflow-x-auto">
      <table className="w-full">
        <thead className="text-left text-[13px] font-semibold text-slate-600">
          <tr>
            <th className="py-2 pr-4">Company</th>
            <th className="py-2 pr-4">Best person to email</th>
            <th className="py-2">First email</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-200">
          {[...found, ...missing].map((c) => (
            <tr key={c.company_id}>
              <td className="py-3 pr-4">
                <Link
                  href={`/companies/${c.company_id}`}
                  className="group flex items-center gap-3 outline-none"
                >
                  <CompanyLogo id={c.company_id} name={c.company_name} size="sm" />
                  <span>
                    <span className="block text-[16px] font-semibold text-slate-900 group-hover:text-indigo-700">
                      {c.company_name}
                    </span>
                    <span className="block text-[14px] text-slate-600">{c.domain}</span>
                  </span>
                </Link>
              </td>
              <td className="py-3 pr-4">
                {c.recommended_contact ? (
                  <>
                    <p className="text-[16px] font-semibold text-slate-900">
                      {c.recommended_contact}
                    </p>
                    <p className="text-[14px] text-slate-600">{c.recommended_title}</p>
                  </>
                ) : (
                  <p className="text-[15px] text-slate-600">No right person found yet</p>
                )}
              </td>
              <td className="py-3">
                {c.recommended_contact ? (
                  <EmailStatus status={emails.get(c.company_id)} />
                ) : (
                  <span className="text-slate-500">—</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function LiveContacts() {
  const overview = useContactsOverview();
  const run = useApi("contacts-emails", (s) => api.latestRun(s));
  // Both, so nobody sees "No email yet" for a moment while the emails load.
  const loading = overview.status === "loading" || run.status === "loading";
  const drafts = run.data ? [...run.data.top, ...run.data.earlier] : [];
  return (
    <div className="space-y-6">
      <LiveHero
        icon={UsersHeroIcon}
        glyph="glyph-purple"
        section="Contacts"
        title="Who to"
        accent="talk to"
      >
        The best person to email at each company.
      </LiveHero>
      {loading && <LoadingState />}
      {overview.status === "error" && (
        <ErrorState error={overview.error} onRetry={overview.reload} />
      )}
      {overview.status === "success" && !loading && (
        <>
          {overview.data.companies.length > 0 && <ContactMetrics data={overview.data} />}
          {overview.data.companies.length === 0 ? (
            <EmptyState title="No contacts yet">
              Open a company that is a fit, then find who to talk to.{" "}
              <Link href="/qualification" className="font-semibold text-indigo-600 hover:underline">
                See companies
              </Link>
            </EmptyState>
          ) : (
            <SectionCard className="min-w-0" title="Who to email at each company">
              <CompanyContacts
                items={overview.data.companies}
                emails={new Map(drafts.map((d) => [d.company_id, d.draft_status]))}
              />
            </SectionCard>
          )}
        </>
      )}
    </div>
  );
}
