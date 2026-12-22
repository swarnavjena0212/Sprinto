import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * Page header for a Live page: brand-washed panel, the section's gradient glyph, a headline with
 * one gradient word, and a short description. Matches the Command Centre and Outreach heroes.
 */
export function LiveHero({
  icon: Icon,
  glyph,
  section,
  title,
  accent,
  actions,
  children,
}: {
  icon: LucideIcon;
  /** A `glyph-*` colour class from globals.css. */
  glyph: string;
  /** Small label above the headline, e.g. "Qualification". */
  section: string;
  /** Headline text before the gradient word(s). */
  title: string;
  /** Headline word(s) shown in the brand gradient. */
  accent?: string;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="hero-panel flex flex-col gap-5 px-6 py-7 sm:flex-row sm:items-end sm:justify-between sm:px-9 sm:py-9">
      <div className="relative">
        <p className="mb-3 flex items-center gap-2 text-[13px] font-medium text-slate-600">
          <span
            className={cn("glyph flex size-7 items-center justify-center rounded-[8px]", glyph)}
          >
            <Icon className="size-[15px]" strokeWidth={2.2} />
          </span>
          {section}
        </p>
        <h1 className="text-[36px] leading-[1.08] font-semibold tracking-[-0.028em] text-slate-900 sm:text-[46px]">
          {title} {accent && <span className="text-gradient">{accent}</span>}
        </h1>
        {children && (
          <p className="mt-3 max-w-3xl text-[16px] leading-relaxed text-slate-600">{children}</p>
        )}
      </div>
      {actions && <div className="relative flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}
