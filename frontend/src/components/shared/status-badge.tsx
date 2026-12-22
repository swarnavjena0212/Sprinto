import { cn } from "@/lib/utils";
import type { Tone } from "@/lib/labels";

const TONE_CLASSES: Record<Tone, string> = {
  positive: "bg-emerald-500/[0.12] text-emerald-700",
  warning: "bg-amber-500/[0.14] text-amber-700",
  negative: "bg-rose-500/[0.11] text-rose-700",
  info: "bg-indigo-600/[0.09] text-indigo-700",
  neutral: "bg-black/[0.05] text-slate-700",
};

const DOT_CLASSES: Record<Tone, string> = {
  positive: "bg-emerald-500",
  warning: "bg-amber-500",
  negative: "bg-rose-500",
  info: "bg-indigo-500",
  neutral: "bg-slate-400",
};

export function StatusBadge({
  label,
  tone,
  dot = true,
  className,
}: {
  label: string;
  tone: Tone;
  dot?: boolean;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-[3px] text-[12px] font-medium whitespace-nowrap",
        TONE_CLASSES[tone],
        className,
      )}
    >
      {dot && <span className={cn("size-1.5 rounded-full", DOT_CLASSES[tone])} />}
      {label}
    </span>
  );
}

/** Small, consistent marker for anything backed by sample data. */
export function SampleTag({ className, label = "Sample" }: { className?: string; label?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full bg-amber-500/[0.14] px-2 py-px text-[11px] font-semibold text-amber-700",
        className,
      )}
    >
      {label}
    </span>
  );
}
