import { CircleAlert, Inbox, LoaderCircle, RotateCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { ApiError } from "@/lib/api/client";

export function LoadingState({ label = "Loading from the backend…" }: { label?: string }) {
  return (
    <div
      role="status"
      className="flex items-center justify-center gap-2 py-10 text-sm text-muted-foreground"
    >
      <LoaderCircle className="size-4 animate-spin text-indigo-500" />
      {label}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  const hint =
    error.kind === "network" || error.kind === "timeout"
      ? "Start the backend (see README → Run locally), then retry."
      : error.code === "database_unavailable"
        ? "The backend is running but cannot reach PostgreSQL. Check that the PostgreSQL service is started."
        : error.kind === "config"
          ? "Add the backend URL to frontend/.env.local and restart the dev server."
          : null;
  return (
    <div role="alert" className="rounded-2xl bg-rose-500/[0.08] p-4">
      <div className="flex items-start gap-3">
        <CircleAlert className="mt-0.5 size-5 shrink-0 text-rose-600" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-rose-900">Could not load live data</p>
          <p className="mt-0.5 text-sm text-rose-800">{error.message}</p>
          {hint && <p className="mt-1 text-xs text-rose-800/80">{hint}</p>}
          <p className="mt-1 text-xs text-rose-800/80">No sample data is shown in its place.</p>
        </div>
        {onRetry && (
          <Button variant="outline" size="sm" onClick={onRetry} className="shrink-0 bg-white">
            <RotateCw /> Retry
          </Button>
        )}
      </div>
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center rounded-2xl bg-slate-50 px-4 py-12 text-center">
      <Inbox className="size-6 text-slate-400" />
      <p className="mt-2 text-sm font-semibold text-slate-700">{title}</p>
      {children && <div className="mt-1 max-w-md text-sm text-muted-foreground">{children}</div>}
    </div>
  );
}
