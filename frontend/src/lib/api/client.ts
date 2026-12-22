/**
 * Central HTTP client for the FastAPI backend.
 *
 * Rules:
 * - Only the public backend URL is known here; no secrets reach the browser.
 * - Every failure becomes an ApiError. Callers show it — nothing here ever
 *   falls back to sample data.
 */
import { plain } from "@/lib/plain";

const DEFAULT_TIMEOUT_MS = 10_000;

export const BACKEND_URL = (process.env.NEXT_PUBLIC_BACKEND_URL ?? "").replace(/\/+$/, "");
export const API_BASE = BACKEND_URL ? `${BACKEND_URL}/api/v1` : "";

export type ApiErrorKind = "config" | "network" | "timeout" | "http";

export class ApiError extends Error {
  constructor(
    readonly kind: ApiErrorKind,
    message: string,
    readonly status?: number,
    readonly code?: string,
    readonly details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type Query = Record<string, string | number | undefined | null | (string | number)[]>;

function buildUrl(path: string, query?: Query): string {
  const url = new URL(`${API_BASE}${path}`);
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value === undefined || value === null || value === "") continue;
    for (const v of Array.isArray(value) ? value : [value]) url.searchParams.append(key, String(v));
  }
  return url.toString();
}

export async function apiRequest<T>(
  path: string,
  init: {
    method?: "GET" | "POST";
    body?: unknown;
    /** Multipart upload; the browser sets the Content-Type boundary itself. */
    form?: FormData;
    query?: Query;
    signal?: AbortSignal;
    /** For calls that wait on the AI. */
    timeoutMs?: number;
  } = {},
): Promise<T> {
  if (!API_BASE) {
    throw new ApiError(
      "config",
      "Backend URL is not configured. Set NEXT_PUBLIC_BACKEND_URL in frontend/.env.local.",
    );
  }

  const timeout = new AbortController();
  const timer = setTimeout(() => timeout.abort(), init.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  const signal = init.signal ? AbortSignal.any([init.signal, timeout.signal]) : timeout.signal;

  let res: Response;
  try {
    res = await fetch(buildUrl(path, init.query), {
      method: init.method ?? "GET",
      headers: {
        Accept: "application/json",
        ...(init.body ? { "Content-Type": "application/json" } : {}),
      },
      body: init.form ?? (init.body ? JSON.stringify(init.body) : undefined),
      signal,
      cache: "no-store",
    });
  } catch (err) {
    if (init.signal?.aborted) throw err; // caller cancelled (e.g. unmounted) — not a user-facing error
    if (timeout.signal.aborted)
      throw new ApiError("timeout", "The backend took too long to respond.");
    throw new ApiError("network", `Cannot reach the backend at ${BACKEND_URL}. Is it running?`);
  } finally {
    clearTimeout(timer);
  }

  const payload = await res.json().catch(() => null);
  if (!res.ok) {
    const err = payload?.error;
    throw new ApiError(
      "http",
      err?.message ? plain(err.message) : `Request failed (${res.status}).`,
      res.status,
      err?.code,
      err ? err.details : payload, // non-standard bodies (e.g. /health 503) are kept for the caller
    );
  }
  return payload as T;
}

export function isAbort(err: unknown): boolean {
  return err instanceof DOMException && err.name === "AbortError";
}
