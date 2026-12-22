import { BadgeCheck, Flame } from "lucide-react";

const SCORE_BANDS = [
  { label: "75+ strong fit", className: "bg-emerald-500" },
  { label: "50–74 partial", className: "bg-amber-500" },
  { label: "<50 weak", className: "bg-rose-500" },
];

/** Plain-language key for the two separate judgements in the table. */
export function TableLegend() {
  return (
    <div className="mb-4 grid gap-3 md:grid-cols-2">
      <div className="flex gap-3 rounded-xl bg-sky-50 p-3.5 ring-1 ring-sky-100">
        <span className="flex size-8 shrink-0 items-center justify-center glyph glyph-cyan rounded-[10px]">
          <BadgeCheck className="size-4" />
        </span>
        <div className="min-w-0">
          <p className="text-sm font-bold text-sky-900">ICP fit — is this our kind of customer?</p>
          <p className="mt-0.5 text-xs text-sky-900/80">
            Series A–C B2B SaaS with compliance and enterprise signals.
          </p>
          <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1">
            {SCORE_BANDS.map((b) => (
              <span
                key={b.label}
                className="flex items-center gap-1.5 text-xs font-medium text-sky-900"
              >
                <span className={`h-1.5 w-4 rounded-full ${b.className}`} />
                {b.label}
              </span>
            ))}
          </div>
        </div>
      </div>
      <div className="flex gap-3 rounded-xl bg-emerald-50 p-3.5 ring-1 ring-emerald-100">
        <span className="flex size-8 shrink-0 items-center justify-center glyph glyph-green rounded-[10px]">
          <Flame className="size-4" />
        </span>
        <div className="min-w-0">
          <p className="text-sm font-bold text-emerald-900">Buying intent — do they need it now?</p>
          <p className="mt-0.5 text-xs text-emerald-900/80">
            Audit in progress, enterprise customers asking, or compliance hiring.
          </p>
          <p className="mt-2 text-xs font-medium text-emerald-900">High → Medium → Low → Unknown</p>
        </div>
      </div>
    </div>
  );
}
