"use client";

/**
 * Demo vs Live mode.
 *
 * - live: every company shown comes from the FastAPI backend. Failures are
 *   shown as errors; nothing falls back to sample data.
 * - demo: the Part 2 sample dataset (lib/sample-data.ts), clearly labelled.
 *
 * The choice is stored in localStorage and shared across tabs.
 */

import { useSyncExternalStore } from "react";

export type DataMode = "live" | "demo";

const KEY = "sprinto.dataMode";
const EVENT = "sprinto:data-mode";
export const DEFAULT_MODE: DataMode = "live";

function read(): DataMode {
  const value = window.localStorage.getItem(KEY);
  return value === "demo" || value === "live" ? value : DEFAULT_MODE;
}

function subscribe(onChange: () => void) {
  const onStorage = (e: StorageEvent) => e.key === KEY && onChange();
  window.addEventListener("storage", onStorage);
  window.addEventListener(EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onStorage);
    window.removeEventListener(EVENT, onChange);
  };
}

export function setDataMode(mode: DataMode) {
  window.localStorage.setItem(KEY, mode);
  window.dispatchEvent(new Event(EVENT));
}

/** Returns null during server render / hydration, then the stored mode. */
export function useDataMode(): DataMode | null {
  return useSyncExternalStore<DataMode | null>(subscribe, read, () => null);
}
