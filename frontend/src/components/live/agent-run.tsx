"use client";

import { useState } from "react";
import { CircleAlert, LoaderCircle, Play, RotateCw } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { StatusBadge } from "@/components/shared/status-badge";
import { ApiError } from "@/lib/api/client";
import { EXECUTION_META } from "@/lib/api/labels";
import type { AgentRun } from "@/lib/api/types";
import { formatDateTime } from "@/lib/labels";

/** Status line + start button for a background agent run (ICP qualification or signal analysis). */
export function AgentRunControls({
  run,
  hasResult,
  startLabel,
  restartLabel,
  blockedReason,
  onStart,
}: {
  run: AgentRun | null | undefined;
  hasResult: boolean;
  startLabel: string;
  restartLabel: string;
  /** When set, the button is disabled and this explains why. */
  blockedReason?: string | null;
  onStart: (again: boolean) => Promise<unknown>;
}) {
  const [starting, setStarting] = useState(false);
  const [configError, setConfigError] = useState<string | null>(null);
  const active = run ? EXECUTION_META[run.status].active : false;

  async function start() {
    setStarting(true);
    setConfigError(null);
    try {
      await onStart(hasResult);
    } catch (err) {
      if (err instanceof ApiError && err.code === "ai_not_configured") setConfigError(err.message);
      else toast.error(err instanceof ApiError ? err.message : "Could not start the run.");
    } finally {
      setStarting(false);
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          onClick={start}
          disabled={starting || active || Boolean(blockedReason)}
          title={blockedReason ?? undefined}
        >
          {starting || active ? (
            <LoaderCircle className="animate-spin" />
          ) : hasResult ? (
            <RotateCw />
          ) : (
            <Play />
          )}
          {hasResult ? restartLabel : startLabel}
        </Button>
        {run && (
          <span className="flex items-center gap-2 text-xs text-slate-600">
            <StatusBadge
              label={EXECUTION_META[run.status].label}
              tone={EXECUTION_META[run.status].tone}
            />
            {active ? "Running in the background…" : `Last run ${formatDateTime(run.created_at)}`}
          </span>
        )}
      </div>
      {blockedReason && <p className="text-xs font-medium text-slate-600">{blockedReason}</p>}
      {run?.status === "failed" && run.error_details && (
        <p className="flex items-start gap-1.5 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-800">
          <CircleAlert className="mt-0.5 size-3.5 shrink-0" /> Last run failed: {run.error_details}
        </p>
      )}
      {configError && (
        <div
          role="alert"
          className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs"
        >
          <p className="font-semibold text-amber-900">AI is not configured</p>
          <p className="text-amber-900">{configError}</p>
          <p className="mt-1 text-amber-800">
            Nothing was run and no result was invented. The key stays on the server — it is never
            sent to this page.
          </p>
        </div>
      )}
    </div>
  );
}
