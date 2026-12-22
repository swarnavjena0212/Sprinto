import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

export type StatTone = "blue" | "cyan" | "green" | "orange" | "purple" | "red" | "gray";

const GLYPH: Record<StatTone, string> = {
  blue: "glyph-blue",
  cyan: "glyph-cyan",
  green: "glyph-green",
  orange: "glyph-orange",
  purple: "glyph-purple",
  red: "glyph-red",
  gray: "glyph-gray",
};

/** A faint wash of the tile's colour in its top corner, so a row of tiles reads as colour at a glance. */
const WASH: Record<StatTone, string> = {
  blue: "rgb(0 113 227 / 0.10)",
  cyan: "rgb(50 173 230 / 0.12)",
  green: "rgb(52 199 89 / 0.12)",
  orange: "rgb(255 149 0 / 0.12)",
  purple: "rgb(175 82 222 / 0.11)",
  red: "rgb(255 59 48 / 0.10)",
  gray: "rgb(0 0 0 / 0.04)",
};

const BAR: Record<StatTone, string> = {
  blue: "bg-[linear-gradient(90deg,#5aa2ff,#0071e3)]",
  cyan: "bg-[linear-gradient(90deg,#7fd3f7,#1c8fc4)]",
  green: "bg-[linear-gradient(90deg,#84dd9f,#248a3d)]",
  orange: "bg-[linear-gradient(90deg,#ffbf6b,#f07800)]",
  purple: "bg-[linear-gradient(90deg,#cd9eef,#9440c4)]",
  red: "bg-[linear-gradient(90deg,#ff9a91,#e0281e)]",
  gray: "bg-slate-500",
};

/**
 * A quiet white tile where the number is the hero: small coloured glyph, label, a large
 * tightly tracked figure, and one line of meaning underneath. Colour marks the category;
 * it never fills the surface.
 */
export function StatTile({
  label,
  value,
  hint,
  icon: Icon,
  tone = "blue",
  total,
  className,
}: {
  label: string;
  value: number | string;
  hint?: string;
  icon: LucideIcon;
  tone?: StatTone;
  /** When given, the value reads as "x of total" with a thin progress line. */
  total?: number;
  className?: string;
}) {
  const pct = typeof value === "number" && total ? Math.round((value / total) * 100) : null;
  return (
    <div
      className={cn(
        "lift relative flex flex-col overflow-hidden rounded-[24px] bg-white p-5 shadow-[var(--shadow-card)]",
        className,
      )}
    >
      <span
        aria-hidden
        className="pointer-events-none absolute -top-16 -right-16 size-44 rounded-full"
        style={{ background: `radial-gradient(circle, ${WASH[tone]} 0%, transparent 70%)` }}
      />
      <div className="flex items-center gap-2">
        <span
          className={cn("glyph flex size-7 items-center justify-center rounded-[8px]", GLYPH[tone])}
        >
          <Icon className="size-[15px]" strokeWidth={2.2} />
        </span>
        <p className="text-[13px] font-medium text-slate-600">{label}</p>
        {pct !== null && (
          <span className="ml-auto text-[12px] font-medium text-slate-500 tabular-nums">
            {pct}%
          </span>
        )}
      </div>
      <p className="mt-4 flex items-baseline gap-1.5 font-[family-name:var(--font-heading)] text-[40px] leading-none font-semibold tracking-[-0.035em] text-slate-900 tabular-nums">
        {value}
        {total !== undefined && (
          <span className="text-[15px] font-medium tracking-normal text-slate-400">/ {total}</span>
        )}
      </p>
      {pct !== null && (
        <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-black/[0.06]" aria-hidden>
          <div className={cn("h-full rounded-full", BAR[tone])} style={{ width: `${pct}%` }} />
        </div>
      )}
      {hint && <p className="mt-3 text-[13px] leading-snug text-slate-500">{hint}</p>}
    </div>
  );
}
