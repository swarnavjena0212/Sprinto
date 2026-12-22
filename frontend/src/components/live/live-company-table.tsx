"use client";

import { useDeferredValue, useState } from "react";
import Link from "next/link";
import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { CompanyLogo } from "@/components/shared/company-logo";
import { StatusBadge } from "@/components/shared/status-badge";
import { api } from "@/lib/api/endpoints";
import { WORKFLOW_META, WORKFLOW_STATUSES } from "@/lib/api/labels";
import type { CompanySort, WorkflowStatus } from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import { EmptyState, ErrorState, LoadingState } from "./api-states";

const PAGE_SIZE = 10;
const SORTS: { value: CompanySort; label: string }[] = [
  { value: "-discovered_at", label: "Newest first" },
  { value: "discovered_at", label: "Oldest first" },
  { value: "name", label: "Name A–Z" },
  { value: "-name", label: "Name Z–A" },
];

export function LiveCompanyTable() {
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search.trim());
  const [status, setStatus] = useState<WorkflowStatus | "all">("all");
  const [sort, setSort] = useState<CompanySort>("-discovered_at");
  const [page, setPage] = useState(1);

  const params = {
    page,
    pageSize: PAGE_SIZE,
    search: deferredSearch,
    status: status === "all" ? undefined : [status],
    sort,
  };
  const res = useApi(JSON.stringify(params), (signal) => api.listCompanies(params, signal));
  const filtered = deferredSearch !== "" || status !== "all";

  function update<T>(setter: (v: T) => void) {
    return (v: T) => {
      setter(v);
      setPage(1);
    };
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center">
        <div className="relative min-w-0 flex-1 md:max-w-xs">
          <Search className="absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-500" />
          <Input
            value={search}
            onChange={(e) => update(setSearch)(e.target.value)}
            placeholder="Search name or domain"
            aria-label="Search live companies"
            className="pl-9"
            maxLength={200}
          />
        </div>
        <Select
          value={status}
          onValueChange={(v) => update(setStatus)(v as WorkflowStatus | "all")}
        >
          <SelectTrigger className="md:w-48" aria-label="Filter by workflow status">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All statuses</SelectItem>
            {WORKFLOW_STATUSES.map((s) => (
              <SelectItem key={s} value={s}>
                {WORKFLOW_META[s].label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={sort} onValueChange={(v) => update(setSort)(v as CompanySort)}>
          <SelectTrigger className="md:w-40" aria-label="Sort">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {SORTS.map((s) => (
              <SelectItem key={s.value} value={s.value}>
                {s.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {res.status === "success" && (
          <span className="text-xs text-muted-foreground md:ml-auto">
            {res.data.total} compan{res.data.total === 1 ? "y" : "ies"}
          </span>
        )}
      </div>

      {res.status === "loading" && <LoadingState label="Loading companies from the backend…" />}
      {res.status === "error" && <ErrorState error={res.error} onRetry={res.reload} />}
      {res.status === "success" &&
        res.data.items.length === 0 &&
        (filtered ? (
          <EmptyState title="No companies match these filters" />
        ) : (
          <EmptyState title="No companies yet">
            Submit websites on{" "}
            <Link href="/discovery" className="font-semibold text-indigo-600 hover:underline">
              Find companies
            </Link>{" "}
            and they will appear here.
          </EmptyState>
        ))}

      {res.status === "success" && res.data.items.length > 0 && (
        <>
          <div className="overflow-x-auto rounded-2xl ring-1 ring-black/[0.06]">
            <Table>
              <TableHeader>
                <TableRow className="bg-slate-50/80">
                  <TableHead>Company</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Industry</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {res.data.items.map((c) => {
                  const meta = WORKFLOW_META[c.workflow_status];
                  return (
                    <TableRow key={c.id} className="hover:bg-indigo-50/40">
                      <TableCell>
                        <Link href={`/companies/${c.id}`} className="flex items-center gap-3">
                          <CompanyLogo id={c.domain} name={c.name} />
                          <span className="min-w-0">
                            <span className="block font-semibold text-slate-900 hover:text-indigo-700">
                              {c.name}
                            </span>
                            <span className="block text-xs text-muted-foreground">{c.domain}</span>
                          </span>
                        </Link>
                      </TableCell>
                      <TableCell>
                        <StatusBadge label={meta.label} tone={meta.tone} />
                      </TableCell>
                      <TableCell className="text-sm">{c.industry ?? <Pending />}</TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>

          <div className="flex items-center justify-between text-sm">
            <span className="text-muted-foreground">
              Page {res.data.page} of {Math.max(res.data.pages, 1)}
            </span>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
              >
                <ChevronLeft /> Previous
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={page >= res.data.pages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next <ChevronRight />
              </Button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

function Pending() {
  return <span className="text-xs text-muted-foreground">Not researched</span>;
}
