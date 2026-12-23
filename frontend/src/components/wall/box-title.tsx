import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

/** A box heading with the same coloured icon tile as the menu and the Home page. */
export function BoxTitle({
  icon: Icon,
  glyph,
  children,
}: {
  icon: LucideIcon;
  glyph: string;
  children: string;
}) {
  return (
    <h2 className="flex items-center gap-2.5 text-[17px] font-semibold text-slate-900">
      <span className={cn("glyph flex size-8 items-center justify-center rounded-[9px]", glyph)}>
        <Icon aria-hidden className="size-[17px]" strokeWidth={2.2} />
      </span>
      {children}
    </h2>
  );
}
