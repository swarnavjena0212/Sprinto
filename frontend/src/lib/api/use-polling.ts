"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, isAbort } from "./client";

/**
 * Fetch now, then again every `intervalMs` while `keepPolling(data)` is true.
 *
 * Keeps showing the last good data while a refresh is in flight (no flicker), and
 * stops on its own once the work reaches a final state. A failed refresh is shown
 * as an error and polling pauses until `refresh()` is called — it never pretends
 * the last data is still current.
 */
export function usePolling<T>(
  key: string,
  fetcher: (signal: AbortSignal) => Promise<T>,
  keepPolling: (data: T) => boolean,
  intervalMs = 2000,
) {
  const [data, setData] = useState<{ key: string; value: T } | null>(null);
  const [error, setError] = useState<{ key: string; value: ApiError } | null>(null);
  const [nonce, setNonce] = useState(0);
  const fetcherRef = useRef(fetcher);
  const keepRef = useRef(keepPolling);
  useEffect(() => {
    fetcherRef.current = fetcher;
    keepRef.current = keepPolling;
  });

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;

    const tick = () => {
      fetcherRef.current(controller.signal).then(
        (value) => {
          setData({ key, value });
          setError(null);
          if (keepRef.current(value)) timer = setTimeout(tick, intervalMs);
        },
        (err: unknown) => {
          if (isAbort(err) || controller.signal.aborted) return;
          setError({
            key,
            value:
              err instanceof ApiError
                ? err
                : new ApiError("network", "Unexpected error while loading."),
          });
        },
      );
    };
    tick();
    return () => {
      controller.abort();
      if (timer) clearTimeout(timer);
    };
  }, [key, intervalMs, nonce]);

  const refresh = useCallback(() => setNonce((n) => n + 1), []);
  return {
    data: data && data.key === key ? data.value : undefined,
    error: error && error.key === key ? error.value : undefined,
    refresh,
  };
}
