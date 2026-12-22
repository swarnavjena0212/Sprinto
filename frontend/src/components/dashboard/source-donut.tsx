"use client";

import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import type { SourceSlice } from "@/lib/data-source";

// Apple system colours: blue, green, orange, cyan, purple.
const COLORS = ["#0071e3", "#34c759", "#ff9500", "#32ade6", "#af52de"];

/** Donut of discovery sources with the total in the centre and a legend beside it. */
export function SourceDonut({ data }: { data: SourceSlice[] }) {
  const total = data.reduce((sum, d) => sum + d.count, 0);

  return (
    <div className="flex flex-col items-center gap-6">
      <div className="relative size-40 shrink-0">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={data}
              dataKey="count"
              nameKey="source"
              innerRadius="64%"
              outerRadius="100%"
              paddingAngle={3}
              cornerRadius={4}
              stroke="none"
            >
              {data.map((d, i) => (
                <Cell key={d.source} fill={COLORS[i % COLORS.length]} />
              ))}
            </Pie>
            <Tooltip
              contentStyle={{
                borderRadius: 10,
                border: "none",
                boxShadow: "0 12px 32px -8px rgb(0 0 0 / 0.14)",
                fontSize: 12,
              }}
              formatter={(v, name) => [`${v} companies`, name]}
            />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="font-[family-name:var(--font-heading)] text-[28px] font-semibold tracking-[-0.03em] tabular-nums">
            {total}
          </span>
          <span className="text-xs text-muted-foreground">Total</span>
        </div>
      </div>
      <ul className="w-full min-w-0 space-y-2.5">
        {data.map((d, i) => (
          <li key={d.source} className="flex items-center gap-2 text-sm">
            <span
              className="size-2.5 rounded-full"
              style={{ background: COLORS[i % COLORS.length] }}
            />
            <span className="flex-1 text-slate-700">{d.source}</span>
            <span className="font-semibold tabular-nums">
              {Math.round((d.count / total) * 100)}%
            </span>
            <span className="w-8 text-right text-xs text-muted-foreground tabular-nums">
              ({d.count})
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
