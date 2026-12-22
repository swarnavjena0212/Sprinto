import type { LucideIcon } from "lucide-react";
import { StatTile, type StatTone } from "@/components/shared/stat-tile";

export type MetricColor = "indigo" | "sky" | "emerald" | "violet" | "rose";

const TONE: Record<MetricColor, StatTone> = {
  indigo: "blue",
  sky: "cyan",
  emerald: "green",
  violet: "purple",
  rose: "red",
};

/** "How many, out of how many, and what does it mean?" — a share of the pipeline, not a bare count. */
export function MetricCard({
  label,
  value,
  total,
  hint,
  icon,
  color,
}: {
  label: string;
  value: number;
  total?: number;
  hint: string;
  icon: LucideIcon;
  color: MetricColor;
}) {
  return (
    <StatTile
      label={label}
      value={value}
      total={total}
      hint={hint}
      icon={icon}
      tone={TONE[color]}
    />
  );
}
