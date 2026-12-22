"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { MailCheck } from "lucide-react";
import { AgentRunControls } from "@/components/live/agent-run";
import { ErrorState } from "@/components/live/api-states";
import { SectionCard } from "@/components/shared/section-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { api } from "@/lib/api/endpoints";
import { EXECUTION_META, OUTREACH_STATUS_META } from "@/lib/api/labels";
import { useApi } from "@/lib/api/use-api";
import { usePolling } from "@/lib/api/use-polling";
import { formatDateTime } from "@/lib/labels";

/** Company page: generate a first-email draft for the selected decision-maker, and list its drafts. */
export function OutreachPanel({
  companyId,
  onRunChange,
}: {
  companyId: string;
  /** Called with a new value whenever a drafting run starts or ends. Must be stable. */
  onRunChange?: (key: string) => void;
}) {
  const [nonce, setNonce] = useState(0);
  const run = usePolling(
    `outreachrun:${companyId}:${nonce}`,
    (s) => api.getDraftingRun(companyId, s),
    (r) => Boolean(r && EXECUTION_META[r.status].active),
  );
  const runKey = `${run.data?.id ?? "none"}:${run.data?.status ?? ""}`;
  useEffect(() => onRunChange?.(runKey), [onRunChange, runKey]);
  const drafts = useApi(`companydrafts:${companyId}:${runKey}`, (s) =>
    api.companyDrafts(companyId, s),
  );
  const items = drafts.data?.items ?? [];

  return (
    <SectionCard
      className="min-w-0"
      title={
        <span className="flex items-center gap-2">
          <MailCheck className="size-4 text-rose-500" /> First email
        </span>
      }
      description="Nothing is sent until you approve it."
    >
      <div className="space-y-4">
        <AgentRunControls
          run={run.data}
          hasResult={items.length > 0}
          startLabel="Write a draft"
          restartLabel="Write another draft"
          onStart={async () => {
            await api.generateDraft(companyId);
            setNonce((n) => n + 1);
          }}
        />
        {run.error && <ErrorState error={run.error} onRetry={run.refresh} />}
        {drafts.status === "error" && <ErrorState error={drafts.error} onRetry={drafts.reload} />}
        {items.length > 0 && (
          <ul className="divide-y divide-black/[0.05]">
            {items.map((d) => (
              <li key={d.id} className="flex items-center justify-between gap-3 py-2.5">
                <div className="min-w-0">
                  <Link
                    href={`/outreach/${d.id}`}
                    className="block truncate text-[14px] font-medium text-indigo-700 hover:underline"
                  >
                    {d.subject}
                  </Link>
                  <p className="text-[12px] text-slate-500">
                    To {d.contact_name} · {formatDateTime(d.created_at)}
                    {d.disagreement_score !== null && ` · disagreement ${d.disagreement_score}`}
                  </p>
                </div>
                <StatusBadge
                  label={OUTREACH_STATUS_META[d.status].label}
                  tone={OUTREACH_STATUS_META[d.status].tone}
                />
              </li>
            ))}
          </ul>
        )}
      </div>
    </SectionCard>
  );
}
