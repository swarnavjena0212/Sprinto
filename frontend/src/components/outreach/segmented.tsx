"use client";

import { cn } from "@/lib/utils";

/** iOS-style segmented control. */
export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="inline-flex rounded-full bg-black/[0.05] p-0.5 text-[13px] font-medium"
    >
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            "pressable rounded-full px-3.5 py-1 transition-colors duration-150",
            value === o.value
              ? "bg-white text-slate-900 shadow-[0_1px_3px_rgb(0_0_0/0.12)]"
              : "text-slate-500 hover:text-slate-800",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
