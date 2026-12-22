"use client";

import { Users as UsersHeroIcon } from "lucide-react";
import { LiveHero } from "@/components/shared/live-hero";
import Link from "next/link";
import { MailCheck, Building2, UserCheck, Users } from "lucide-react";
import { SectionCard } from "@/components/shared/section-card";
import { StatTile } from "@/components/shared/stat-tile";
import { StatusBadge } from "@/components/shared/status-badge";
import { api } from "@/lib/api/endpoints";
import { DISCOVERY_STATUS_LABEL } from "@/lib/api/labels";
import type { ContactsOverview } from "@/lib/api/types";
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

export function LiveContacts() {
  const overview = useContactsOverview();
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
      {overview.status === "loading" && <LoadingState />}
      {overview.status === "error" && (
        <ErrorState error={overview.error} onRetry={overview.reload} />
      )}
      {overview.status === "success" && (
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
            <SectionCard className="min-w-0" title="Companies">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs font-bold text-slate-500 uppercase">
                    <tr>
                      <th className="py-2 pr-3">Company</th>
                      <th className="py-2 pr-3">Recommended contact</th>
                      <th className="py-2">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {overview.data.companies.map((c) => (
                      <tr key={c.company_id}>
                        <td className="py-2 pr-3">
                          <Link
                            href={`/companies/${c.company_id}`}
                            className="font-semibold text-indigo-700 hover:underline"
                          >
                            {c.company_name}
                          </Link>
                          <p className="text-xs text-slate-500">{c.domain}</p>
                        </td>
                        <td className="py-2 pr-3">
                          {c.recommended_contact ? (
                            <>
                              <p className="font-medium text-slate-900">{c.recommended_contact}</p>
                              <p className="text-xs text-slate-500">
                                {c.recommended_title}
                                {c.recommended_by === "reviewer" && " · chosen by reviewer"}
                              </p>
                            </>
                          ) : (
                            <span className="text-slate-500">None identified</span>
                          )}
                        </td>
                        <td className="py-2">
                          <StatusBadge
                            label={DISCOVERY_STATUS_LABEL[c.discovery_status] ?? c.discovery_status}
                            tone={
                              c.discovery_status === "completed"
                                ? "positive"
                                : c.discovery_status === "failed"
                                  ? "negative"
                                  : "warning"
                            }
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </SectionCard>
          )}
        </>
      )}
    </div>
  );
}
