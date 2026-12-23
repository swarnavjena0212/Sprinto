"use client";

import Link from "next/link";
import { Fragment, Suspense } from "react";
import { ArrowUpRight } from "lucide-react";
import { usePathname } from "next/navigation";
import { MENU_ITEMS } from "@/lib/navigation";
import { sectionColor } from "@/lib/section-colors";
import { cn } from "@/lib/utils";

function isActive(pathname: string, href: string) {
  if (href === "/") return pathname === "/" || pathname.startsWith("/companies");
  return pathname === href || pathname.startsWith(`${href}/`);
}

/**
 * Navigation list, shared by the desktop sidebar and the mobile sheet.
 * macOS-style: a coloured tile per section, a soft grey selection, no heavy fills.
 */
export function SidebarNav({ onNavigate }: { onNavigate?: () => void }) {
  // The pathname is request data: reading it inside <Suspense> lets dynamic routes
  // (e.g. /discovery/batches/[id]) prerender the shell and stream the active state in.
  return (
    <Suspense fallback={<NavList pathname={null} onNavigate={onNavigate} />}>
      <ActiveNavList onNavigate={onNavigate} />
    </Suspense>
  );
}

function ActiveNavList({ onNavigate }: { onNavigate?: () => void }) {
  return <NavList pathname={usePathname()} onNavigate={onNavigate} />;
}

function NavList({ pathname, onNavigate }: { pathname: string | null; onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="flex flex-col gap-0.5">
      {MENU_ITEMS.map((item, i) => {
        const active = pathname !== null && isActive(pathname, item.href);
        const Icon = item.icon;
        return (
          <Fragment key={item.href}>
            {item.group && item.group !== MENU_ITEMS[i - 1]?.group && (
              <p className="px-2 pt-4 pb-1 text-[12.5px] font-semibold text-slate-500">
                {item.group}
              </p>
            )}
            <Link
              href={item.href}
              target={item.newTab ? "_blank" : undefined}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={cn(
                "pressable group flex items-center gap-2.5 rounded-[11px] px-2 py-[7px] text-[14.5px]",
                active
                  ? "bg-white font-semibold text-slate-900 shadow-[0_0_0_1px_rgb(0_0_0/0.04),0_1px_2px_rgb(0_0_0/0.05),0_6px_16px_-6px_rgb(40_40_120/0.22)]"
                  : "text-slate-700 hover:bg-white/60 hover:text-slate-900",
              )}
            >
              <span
                className={cn(
                  "flex size-6 shrink-0 items-center justify-center rounded-[7px] transition-transform duration-300 ease-[var(--ease-apple)] group-hover:scale-110",
                  sectionColor(item.href).chip,
                )}
              >
                <Icon className="size-[14px]" strokeWidth={2.2} />
              </span>
              <span className="truncate">{item.label}</span>
              {item.newTab && (
                <>
                  <ArrowUpRight className="ml-auto size-3.5 text-slate-500" aria-hidden />
                  <span className="sr-only">(opens in a new tab)</span>
                </>
              )}
            </Link>
          </Fragment>
        );
      })}
    </nav>
  );
}

export function BrandMark() {
  return (
    <div className="flex items-center gap-2.5">
      <div className="glyph flex size-8 items-center justify-center rounded-[10px] bg-[linear-gradient(135deg,var(--brand-a),var(--brand-b)_55%,var(--brand-c))] text-[15px] font-bold [--glyph-shadow:rgb(110_92_230/0.5)]">
        S
      </div>
      <div className="leading-tight">
        <div className="text-[14px] font-semibold tracking-[-0.01em] text-slate-900">
          Sprinto AI
        </div>
        <div className="text-[11.5px] text-slate-500">Lead Intelligence</div>
      </div>
    </div>
  );
}

export function SidebarPanel({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <div className="material flex h-full flex-col border-r border-black/[0.06]">
      <div className="flex h-16 items-center px-5">
        <BrandMark />
      </div>
      <div className="flex-1 overflow-y-auto px-3 py-3">
        <SidebarNav onNavigate={onNavigate} />
      </div>
    </div>
  );
}

export function AppSidebar() {
  return (
    <aside className="sticky top-0 hidden h-svh w-60 shrink-0 lg:block">
      <SidebarPanel />
    </aside>
  );
}
