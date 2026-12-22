"use client";

import type { ReactNode } from "react";
import { useDataMode } from "@/lib/data-mode";
import { LoadingState } from "./api-states";

/** Renders exactly one of the two views, never a mix of live and sample data. */
export function ModeView({ live, demo }: { live: ReactNode; demo: ReactNode }) {
  const mode = useDataMode();
  if (mode === null) return <LoadingState label="Loading workspace…" />;
  return <>{mode === "live" ? live : demo}</>;
}
