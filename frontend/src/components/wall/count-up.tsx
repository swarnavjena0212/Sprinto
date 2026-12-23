"use client";

import { useEffect, useRef, useState } from "react";

const MS = 900;

/** A number that runs to its new value from the one on screen. */
export function CountUp({
  value,
  format = (n) => String(Math.round(n)),
}: {
  value: number | undefined;
  format?: (n: number) => string;
}) {
  const [shown, setShown] = useState(0);
  const current = useRef(0);

  useEffect(() => {
    if (value === undefined) return;
    const from = current.current;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let start: number | undefined;
    let frame = requestAnimationFrame(function step(t) {
      start ??= t;
      const p = still ? 1 : Math.min(1, (t - start) / MS);
      current.current = from + (value - from) * (1 - (1 - p) ** 4);
      setShown(current.current);
      if (p < 1) frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, [value]);

  return <>{value === undefined ? "–" : format(shown)}</>;
}
