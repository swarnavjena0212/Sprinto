"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError, isAbort } from "./client";

export type ApiState<T> =
  | { status: "loading"; data?: undefined; error?: undefined }
  | { status: "error"; data?: undefined; error: ApiError }
  | { status: "success"; data: T; error?: undefined };

/**
 * Fetches when `key` changes; cancels stale requests.
 *
 * Loading is derived (the stored result belongs to an older key) instead of
 * being set inside the effect, so there is no flash of stale data and no
 * synchronous setState in the effect body.
 */
export function useApi<T>(key: string | null, fetcher: (signal: AbortSignal) => Promise<T>) {
  const [nonce, setNonce] = useState(0);
  const fullKey = key === null ? null : `${key}#${nonce}`;
  const [result, setResult] = useState<{
    key: string;
    state: ApiState<T>;
  } | null>(null);

  useEffect(() => {
    if (fullKey === null) return;
    const controller = new AbortController();
    fetcher(controller.signal).then(
      (data) => setResult({ key: fullKey, state: { status: "success", data } }),
      (err: unknown) => {
        if (isAbort(err) || controller.signal.aborted) return;
        const error =
          err instanceof ApiError
            ? err
            : new ApiError("network", "Unexpected error while loading data.");
        setResult({ key: fullKey, state: { status: "error", error } });
      },
    );
    return () => controller.abort();
    // fetcher is intentionally excluded: `key` must capture everything it depends on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fullKey]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const state: ApiState<T> =
    result && result.key === fullKey ? result.state : { status: "loading" };
  return { ...state, reload } as ApiState<T> & { reload: () => void };
}
