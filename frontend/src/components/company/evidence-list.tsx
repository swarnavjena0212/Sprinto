import { FileSearch } from "lucide-react";
import { formatDateTime } from "@/lib/labels";
import type { Evidence } from "@/lib/types";

export function EvidenceList({ evidence }: { evidence: Evidence[] }) {
  if (evidence.length === 0) {
    return (
      <div className="flex items-center gap-3 rounded-lg border border-dashed px-4 py-5 text-sm text-muted-foreground">
        <FileSearch className="size-4 text-slate-300" />
        No evidence collected yet.
      </div>
    );
  }

  return (
    <ul className="space-y-3">
      {evidence.map((e) => (
        <li key={e.id} className="rounded-lg border p-3.5">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="text-sm font-medium">{e.pageTitle}</p>
            <span className="text-xs text-muted-foreground">
              Collected {formatDateTime(e.collectedAt)}
            </span>
          </div>
          <p className="mt-0.5 font-mono text-xs break-all text-muted-foreground">{e.sourceUrl}</p>
          <blockquote className="mt-2.5 border-l-2 border-indigo-200 pl-3 text-sm text-slate-700">
            “{e.excerpt}”
          </blockquote>
          <p className="mt-2 text-xs text-muted-foreground">
            Supports: <span className="font-medium text-slate-700">{e.supports}</span>
          </p>
        </li>
      ))}
    </ul>
  );
}
