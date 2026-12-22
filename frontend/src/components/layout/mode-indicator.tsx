"use client";

import { Check, Database, FlaskConical, RotateCw } from "lucide-react";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { BACKEND_URL } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import { useApi } from "@/lib/api/use-api";
import { setDataMode, useDataMode, type DataMode } from "@/lib/data-mode";
import { cn } from "@/lib/utils";

const MODES: { value: DataMode; title: string; body: string }[] = [
  {
    value: "live",
    title: "Live mode",
    body: "Companies come from the FastAPI backend and PostgreSQL. Errors are shown — never replaced with sample data.",
  },
  {
    value: "demo",
    title: "Demo mode",
    body: "Fictional sample companies (.example domains) to show the full planned dashboard. Nothing is stored.",
  },
];

export function ModeIndicator() {
  const mode = useDataMode();
  const live = mode === "live";
  const health = useApi(live ? "health" : null, (signal) => api.health(signal));

  const dot =
    health.status === "success" && health.data.status === "ok"
      ? "bg-emerald-500"
      : health.status === "loading"
        ? "bg-slate-400"
        : "bg-rose-500";

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          disabled={mode === null}
          className={cn(
            "inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold whitespace-nowrap transition-colors",
            live
              ? "border-emerald-300 bg-emerald-50 text-emerald-800 hover:bg-emerald-100"
              : "border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100",
          )}
        >
          {live ? (
            <>
              <span className={cn("size-2 rounded-full", dot)} />
              <Database className="size-3.5" />
              Live<span className="hidden sm:inline"> Mode</span>
            </>
          ) : (
            <>
              <FlaskConical className="size-3.5" />
              Demo<span className="hidden sm:inline"> Mode</span>
            </>
          )}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-80 p-3">
        <p className="text-sm font-semibold">Data source</p>
        <div role="radiogroup" aria-label="Data source" className="mt-2 space-y-2">
          {MODES.map((m) => {
            const selected = mode === m.value;
            return (
              <button
                key={m.value}
                type="button"
                role="radio"
                aria-checked={selected}
                onClick={() => setDataMode(m.value)}
                className={cn(
                  "flex w-full gap-2 rounded-lg border p-2.5 text-left transition-colors",
                  selected ? "border-indigo-300 bg-indigo-50" : "hover:bg-slate-50",
                )}
              >
                <span
                  className={cn(
                    "mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full border",
                    selected ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-300",
                  )}
                >
                  {selected && <Check className="size-3" />}
                </span>
                <span>
                  <span className="block text-sm font-semibold">{m.title}</span>
                  <span className="block text-xs leading-relaxed text-muted-foreground">
                    {m.body}
                  </span>
                </span>
              </button>
            );
          })}
        </div>

        {live && (
          <div className="mt-3 rounded-lg bg-slate-50 p-2.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-semibold">Backend status</span>
              <button
                type="button"
                onClick={health.reload}
                className="inline-flex items-center gap-1 text-indigo-600 hover:underline"
              >
                <RotateCw className="size-3" /> Check
              </button>
            </div>
            <p className="mt-1 text-muted-foreground">
              {health.status === "loading" && "Checking…"}
              {health.status === "error" && health.error.message}
              {health.status === "success" &&
                `API ok · database ${health.data.database === "ok" ? "ok" : "unavailable"}`}
            </p>
            <p className="mt-1 truncate font-mono text-[11px] text-slate-500">
              {BACKEND_URL || "not configured"}
            </p>
          </div>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
