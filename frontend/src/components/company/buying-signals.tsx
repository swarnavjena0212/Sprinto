import { TrendingUp } from "lucide-react";
import type { BuyingSignal } from "@/lib/types";

export function BuyingSignals({ signals }: { signals: BuyingSignal[] }) {
  if (signals.length === 0) {
    return (
      <div className="flex items-center gap-3 rounded-lg border border-dashed px-4 py-5 text-sm text-muted-foreground">
        <TrendingUp className="size-4 text-slate-300" />
        No buying signals found yet.
      </div>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b text-left text-xs text-muted-foreground">
            <th className="pb-2 font-medium">Signal category</th>
            <th className="pb-2 font-medium">Description</th>
            <th className="pb-2 font-medium">Source</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {signals.map((s, i) => (
            <tr key={i} className="align-top">
              <td className="py-2.5 pr-4 whitespace-nowrap">
                <span className="rounded-md bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700">
                  {s.category}
                </span>
              </td>
              <td className="py-2.5 pr-4 text-slate-700">{s.description}</td>
              <td className="py-2.5 whitespace-nowrap">
                <div className="font-medium text-slate-700">{s.source}</div>
                <div className="font-mono text-xs text-muted-foreground">{s.sourceUrl}</div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
