"use client";

import type { ReactNode } from "react";
import { ArrowUpRight, X, type LucideIcon } from "lucide-react";
import { Dialog } from "radix-ui";
import { cn } from "@/lib/utils";

/** One tile: a name and one big thing to see. A click anywhere on it opens the details. */
export function Box({
  title,
  icon: Icon,
  glyph,
  tint,
  face,
  aside,
  tall,
  wide,
  className,
  children,
}: {
  title: string;
  icon: LucideIcon;
  glyph: string;
  tint: string;
  /** All that shows on the dashboard itself. */
  face: ReactNode;
  /** Beside the name, once open. */
  aside?: ReactNode;
  tall?: boolean;
  wide?: boolean;
  className?: string;
  children: ReactNode;
}) {
  const style = { "--tint": tint } as React.CSSProperties;
  const badge = (
    <span
      className={cn("glyph flex size-9 shrink-0 items-center justify-center rounded-[10px]", glyph)}
    >
      <Icon aria-hidden className="size-5" strokeWidth={2.2} />
    </span>
  );
  return (
    <Dialog.Root>
      <section
        className={cn("wall-box wall-tile group relative flex min-h-0 flex-col p-5", className)}
        style={style}
      >
        <h2 className="flex shrink-0 items-center gap-3 text-[19px] font-semibold tracking-[-0.015em] text-slate-900">
          {badge}
          <Dialog.Trigger className="rounded-md text-left outline-none after:absolute after:inset-0 after:cursor-pointer after:rounded-[24px] focus-visible:after:ring-4 focus-visible:after:ring-ring/50">
            {title}
          </Dialog.Trigger>
          <ArrowUpRight
            aria-hidden
            className="ml-auto size-5 text-slate-400 transition-colors group-hover:text-slate-900"
          />
        </h2>
        <div className="flex min-h-0 flex-1 flex-col items-center justify-center text-center">
          {face}
        </div>
      </section>
      <Dialog.Portal>
        <Dialog.Overlay className="wall-veil fixed inset-0 z-40" />
        <Dialog.Content
          aria-describedby={undefined}
          style={style}
          className={cn(
            "wall-box wall-open fixed inset-x-3 top-1/2 z-40 mx-auto flex max-h-[90svh] flex-col p-6 outline-none",
            tall && "h-[min(90svh,760px)]",
            wide ? "max-w-[1120px]" : "max-w-[680px]",
          )}
        >
          <div className="mb-5 flex shrink-0 flex-wrap items-center gap-3">
            {badge}
            <Dialog.Title className="text-[24px] font-semibold tracking-[-0.02em] text-slate-900">
              {title}
            </Dialog.Title>
            {aside}
            <Dialog.Close
              aria-label="Close"
              className="ml-auto flex size-10 items-center justify-center rounded-full bg-slate-100 text-slate-900 outline-none hover:bg-slate-200 focus-visible:ring-4 focus-visible:ring-ring/50"
            >
              <X aria-hidden className="size-5" />
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
