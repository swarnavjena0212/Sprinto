"use client";

import { useSyncExternalStore } from "react";
import Link from "next/link";
import { ArrowRight, Ban, FlaskConical, Mail, MailCheck, Radar, Users } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";

/** The Growth Lead's first name, shown in the greeting. */
const FIRST_NAME = "Swarnav";

interface Greeting {
  /** Plain first line of the headline. */
  hello: string;
  /** Second line, shown in the brand gradient. */
  punch: string;
}

/**
 * Morning 5–12, afternoon 12–17, evening 17–22, night 22–5.
 * Evening swaps the usual line for a punchier one; night gets its own opener.
 */
function greetingFor(hour: number): Greeting {
  if (hour >= 22 || hour < 5) return { hello: "Up, night owl?", punch: "Here's who matters." };
  if (hour < 12) return { hello: `Good morning, ${FIRST_NAME}.`, punch: "Here's who matters." };
  if (hour < 17) return { hello: `Good afternoon, ${FIRST_NAME}.`, punch: "Here's who matters." };
  return { hello: `Good evening, ${FIRST_NAME}.`, punch: "Finish the day strong." };
}

const subscribe = () => () => {};
const SERVER_GREETING: Greeting = {
  hello: `Welcome back, ${FIRST_NAME}.`,
  punch: "Here's who matters.",
};

/** Greeting depends on the viewer's clock, so it is computed on the client only. */
export function useGreeting(): Greeting {
  // The hour (not the object) is the snapshot, so React sees a stable value between renders.
  const hour = useSyncExternalStore(
    subscribe,
    () => new Date().getHours(),
    () => -1,
  );
  return hour < 0 ? SERVER_GREETING : greetingFor(hour);
}

export interface WeekSummary {
  contact: number;
  review: number;
  drafts: number;
  rejected: number;
}

function SummaryChip({
  icon: Icon,
  count,
  label,
  glyph,
}: {
  icon: LucideIcon;
  count: number;
  label: string;
  glyph: string;
}) {
  return (
    <a
      href="#priority-companies"
      className="pressable lift group flex flex-col rounded-[20px] bg-white/85 p-4 shadow-[var(--shadow-card)] backdrop-blur-md"
    >
      <span className="flex items-center justify-between">
        <span className={`glyph flex size-9 items-center justify-center rounded-[11px] ${glyph}`}>
          <Icon className="size-[17px]" strokeWidth={2.2} />
        </span>
        <ArrowRight
          aria-hidden
          className="size-4 -translate-x-1 text-slate-400 opacity-0 transition-all duration-300 group-hover:translate-x-0 group-hover:opacity-100"
        />
      </span>
      <span className="mt-3 block font-[family-name:var(--font-heading)] text-[30px] leading-none font-semibold tracking-[-0.03em] text-slate-900 tabular-nums">
        {count}
      </span>
      <span className="mt-1.5 block text-[13px] leading-snug text-slate-500">{label}</span>
    </a>
  );
}

export function WelcomeSection({ summary }: { summary: WeekSummary }) {
  const greeting = useGreeting();
  return (
    <section className="hero-panel px-6 pt-7 pb-6 sm:px-10 sm:pt-10 sm:pb-8">
      <div className="relative flex flex-col gap-6 sm:flex-row sm:items-end sm:justify-between">
        <div className="max-w-2xl">
          <p className="inline-flex items-center gap-1.5 rounded-full bg-white/80 px-3 py-1 text-[12.5px] font-medium text-slate-600 shadow-[0_0_0_1px_rgb(0_0_0/0.05)]">
            <FlaskConical className="size-3.5 text-violet-600" /> Demo · sample data
          </p>
          <h1 className="mt-4 text-[44px] font-semibold text-slate-900 sm:text-[60px]">
            {greeting.hello} <span className="text-gradient">{greeting.punch}</span>
          </h1>
          <p className="mt-4 text-[17px] leading-relaxed text-slate-600">
            See which companies to prioritise, why they matter, and the evidence behind each
            decision.
          </p>
        </div>
        <Button asChild size="lg" className="shrink-0">
          <Link href="/discovery">
            <Radar /> Discover companies
          </Link>
        </Button>
      </div>
      <p className="relative mt-9 mb-3 text-[13px] font-semibold text-slate-500">
        This week at a glance
      </p>
      <div className="relative grid grid-cols-2 gap-3 lg:grid-cols-4">
        <SummaryChip
          icon={Mail}
          count={summary.contact}
          label="Ready to contact"
          glyph="glyph-green"
        />
        <SummaryChip
          icon={Users}
          count={summary.review}
          label="Need your review"
          glyph="glyph-orange"
        />
        <SummaryChip
          icon={MailCheck}
          count={summary.drafts}
          label="Drafts to approve"
          glyph="glyph-blue"
        />
        <SummaryChip icon={Ban} count={summary.rejected} label="Not a fit" glyph="glyph-gray" />
      </div>
    </section>
  );
}
