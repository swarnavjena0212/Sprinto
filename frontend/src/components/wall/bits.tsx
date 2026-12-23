import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";

/** People are real, but no email reaches them during the demo. */
export function DemoOnly() {
  return (
    <span className="shrink-0 rounded-full bg-amber-100 px-2 py-0.5 text-[12px] font-semibold text-amber-900">
      Demo only
    </span>
  );
}

/** The one big thing on a tile, with at most two words under it. */
export function Big({ children, label }: { children: ReactNode; label?: string }) {
  return (
    <>
      <p className="wall-big">{children}</p>
      {label && <p className="wall-note mt-2">{label}</p>}
    </>
  );
}

/** What an opened tile shows before anything has happened. */
export function Waiting({ icon: Icon, children }: { icon: LucideIcon; children: string }) {
  return (
    <div className="flex min-h-48 flex-1 flex-col items-center justify-center gap-3 text-center">
      <span className="relative flex size-14 items-center justify-center rounded-full bg-[var(--tint)] text-white">
        <span aria-hidden className="wall-pulse bg-[var(--tint)]" />
        <Icon aria-hidden className="relative size-6" />
      </span>
      <p className="wall-note">{children}</p>
    </div>
  );
}
