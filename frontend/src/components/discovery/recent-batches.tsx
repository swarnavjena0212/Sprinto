"use client";

import Link from "next/link";
import { SectionCard } from "@/components/shared/section-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { ErrorState, LoadingState } from "@/components/live/api-states";
import { api } from "@/lib/api/endpoints";
import { BATCH_META } from "@/lib/api/labels";
import { useApi } from "@/lib/api/use-api";

export function RecentBatches() {
  const batches = useApi("recent-batches", (signal) => api.listBatches(signal));
  return (
    <SectionCard title="Recent batches" description="Open a batch to see its progress and results.">
      {batches.status === "loading" && <LoadingState />}
      {batches.status === "error" && <ErrorState error={batches.error} onRetry={batches.reload} />}
      {batches.status === "success" &&
        (batches.data.length === 0 ? (
          <p className="text-sm font-medium text-slate-600">No discovery batches yet.</p>
        ) : (
          <ul className="divide-y rounded-lg border">
            {batches.data.map((b) => {
              const m = BATCH_META[b.status];
              return (
                <li key={b.id}>
                  <Link
                    href={`/discovery/batches/${b.id}`}
                    className="flex items-center gap-3 px-3 py-2 hover:bg-slate-50"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-semibold text-slate-900">
                        {b.file_name ?? "Pasted list"} · {b.received} entr
                        {b.received === 1 ? "y" : "ies"}
                      </p>
                      <p className="text-[13px] font-medium text-slate-600">
                        {new Date(b.submitted_at).toLocaleString()}
                      </p>
                    </div>
                    <StatusBadge label={m.label} tone={m.tone} />
                  </Link>
                </li>
              );
            })}
          </ul>
        ))}
    </SectionCard>
  );
}
