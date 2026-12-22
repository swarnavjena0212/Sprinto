"use client";

import { Suspense, useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import { Bell, ChevronDown, LogOut, Menu, Settings, UserRound } from "lucide-react";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { usePathname } from "next/navigation";
import { NAV_ITEMS } from "@/lib/navigation";
import { SidebarPanel } from "./sidebar-nav";
import { GlobalSearch } from "./global-search";
import { ModeIndicator } from "./mode-indicator";

function Notifications() {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          aria-label="Notifications"
          className="pressable flex size-8 items-center justify-center rounded-full text-slate-600 hover:bg-black/[0.05] hover:text-slate-900"
        >
          <Bell className="size-4" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-72">
        <DropdownMenuLabel>Notifications</DropdownMenuLabel>
        <DropdownMenuSeparator />
        <div className="px-2 py-6 text-center">
          <Bell className="mx-auto size-5 text-slate-300" />
          <p className="mt-2 text-sm font-medium">You&apos;re all caught up</p>
          <p className="mt-1 text-xs text-muted-foreground">
            Alerts for flagged companies and drafts awaiting approval will appear here once
            workflows run (roadmap phase 8).
          </p>
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function ProfileMenu() {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className="pressable flex items-center gap-2 rounded-full py-1 pr-2 pl-1 hover:bg-black/[0.05]"
          aria-label="Open profile menu"
        >
          <Avatar className="size-7">
            <AvatarFallback className="bg-[linear-gradient(135deg,var(--brand-a),var(--brand-b)_60%,var(--brand-c))] text-[11px] font-semibold text-white">
              GL
            </AvatarFallback>
          </Avatar>
          <span className="hidden text-left leading-tight xl:block">
            <span className="block text-sm font-semibold">Growth Lead</span>
            <span className="block text-xs text-muted-foreground">Sprinto</span>
          </span>
          <ChevronDown className="hidden size-3.5 text-slate-500 xl:block" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuLabel className="font-normal">
          <div className="text-sm font-medium">Growth Lead</div>
          <div className="text-xs text-muted-foreground">Sprinto · Growth workspace</div>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuItem asChild>
            <Link href="/settings">
              <UserRound />
              Profile & preferences
            </Link>
          </DropdownMenuItem>
          <DropdownMenuItem asChild>
            <Link href="/settings">
              <Settings />
              Workspace settings
            </Link>
          </DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem
          onSelect={() =>
            toast.info("Sign-in isn't set up yet", {
              description: "Authentication is planned for roadmap phase 10.",
            })
          }
        >
          <LogOut />
          Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function PageTitle() {
  const pathname = usePathname();
  if (pathname.startsWith("/companies/")) return "Company";
  if (pathname.startsWith("/discovery/")) return "Find companies";
  return NAV_ITEMS.find((n) => n.href === pathname)?.label ?? "Sprinto AI";
}

export function Topbar() {
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <header className="material sticky top-0 z-40 flex h-14 items-center gap-4 border-b border-black/[0.06] px-4 sm:px-6 lg:px-8">
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetTrigger asChild>
          <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open navigation">
            <Menu className="size-5" />
          </Button>
        </SheetTrigger>
        <SheetContent side="left" className="w-64 border-none p-0">
          <SheetTitle className="sr-only">Navigation</SheetTitle>
          <SidebarPanel onNavigate={() => setMobileOpen(false)} />
        </SheetContent>
      </Sheet>

      <div className="hidden min-w-0 leading-tight md:block">
        <p className="truncate text-[15px] font-semibold tracking-[-0.01em] text-slate-900">
          <Suspense fallback="Sprinto AI">
            <PageTitle />
          </Suspense>
        </p>
      </div>

      <div className="flex min-w-0 flex-1 justify-center px-2">
        <GlobalSearch />
      </div>

      <div className="flex items-center gap-1.5 sm:gap-2">
        <ModeIndicator />
        <Notifications />
        <ProfileMenu />
      </div>
    </header>
  );
}
