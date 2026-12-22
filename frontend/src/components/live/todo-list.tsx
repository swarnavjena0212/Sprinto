"use client";

import Link from "next/link";
import { ArrowRight, CalendarClock, Hand, MailCheck } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { SectionCard } from "@/components/shared/section-card";
import { api } from "@/lib/api/endpoints";
import type { MeetingList } from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import { cn } from "@/lib/utils";
import { ErrorState } from "./api-states";

interface Todo {
  icon: LucideIcon;
  glyph: string;
  title: string;
  hint: string;
  href: string;
}

const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** What waits for the user and the run above does not already show: people first, then older drafts. */
export function TodoList({
  meetings,
  shownDrafts,
}: {
  meetings: MeetingList | undefined;
  /** Drafts of the current run: they are reviewed in its own panel. */
  shownDrafts: string[];
}) {
  const conversations = useApi("agent-conversations", (s) => api.conversations(s));
  const drafts = useApi("todo-drafts", (s) => api.outreachQueue({}, s));

  const sources = [conversations, drafts];
  const failed = sources.find((s) => s.status === "error");
  const loading = sources.some((s) => s.status === "loading");

  const todos: Todo[] = [];
  const handed = conversations.data?.items.filter((t) => t.stage === "handed_off") ?? [];
  if (handed.length)
    todos.push({
      icon: Hand,
      glyph: "glyph-orange",
      title:
        handed.length === 1
          ? `Reply to ${handed[0].company_name}`
          : `Reply to ${handed.length} prospects`,
      hint: "The agent was unsure and left this to you",
      href: "/conversations",
    });
  const moves = meetings?.items.filter((m) => m.requests.some((r) => r.status === "pending")) ?? [];
  if (moves.length)
    todos.push({
      icon: CalendarClock,
      glyph: "glyph-indigo",
      title: `Answer ${count(moves.length, "request", "requests")} to move a meeting`,
      hint: "Accept the new time or keep the old one",
      href: "/meetings",
    });
  const open =
    drafts.data?.items.filter(
      (d) => d.status !== "sent" && d.status !== "rejected" && !shownDrafts.includes(d.id),
    ) ?? [];
  if (open.length)
    todos.push({
      icon: MailCheck,
      glyph: "glyph-pink",
      title:
        open.length === 1
          ? `Read and send the email to ${open[0].company_name}`
          : `Read and send ${open.length} emails`,
      hint: "Nothing goes out until you approve it",
      href: open.length === 1 ? `/outreach/${open[0].id}` : "/outreach",
    });
  if (loading || (!failed && todos.length === 0)) return null;

  return (
    <SectionCard title="What to do next">
      {failed?.error && <ErrorState error={failed.error} onRetry={failed.reload} />}
      {todos.length > 0 && (
        <ul className="divide-y divide-slate-200/80">
          {todos.map((t) => (
            <li key={t.href}>
              <Link
                href={t.href}
                className="group -mx-3 flex items-center gap-4 rounded-2xl px-3 py-3.5 transition-colors hover:bg-slate-50"
              >
                <span
                  className={cn(
                    "glyph flex size-10 shrink-0 items-center justify-center rounded-[12px]",
                    t.glyph,
                  )}
                >
                  <t.icon className="size-5" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[17px] leading-snug font-semibold text-slate-900">
                    {t.title}
                  </span>
                  <span className="block text-[14.5px] text-slate-600">{t.hint}</span>
                </span>
                <ArrowRight className="size-5 shrink-0 text-slate-400 transition-transform group-hover:translate-x-0.5" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}
