import {
  Activity,
  BadgeCheck,
  CalendarClock,
  FileSearch,
  LayoutDashboard,
  MailCheck,
  MessagesSquare,
  Radar,
  Settings,
  Sparkles,
  TrendingUp,
  Users,
  type LucideIcon,
} from "lucide-react";

/**
 * - functional: works in the browser today (with sample data where noted)
 * - planned: placeholder page; the feature arrives in the listed roadmap phase
 */
export type NavStatus = "functional" | "planned";

/** Where a page sits in the workflow. Planned pages have no group and stay out of the menu. */
export type NavGroup = "Find" | "Reach out" | "Book";

export interface NavItem {
  group?: NavGroup;
  href: string;
  label: string;
  icon: LucideIcon;
  status: NavStatus;
  /** Full screen without the menu, so it opens in its own tab. */
  newTab?: boolean;
  /** Shown on placeholder pages. */
  purpose: string;
  willShow: string[];
  phase: number | null;
}

export const NAV_ITEMS: NavItem[] = [
  {
    href: "/",
    label: "Home",
    icon: LayoutDashboard,
    status: "functional",
    purpose: "Prioritise companies and see why.",
    willShow: [],
    phase: null,
  },
  {
    href: "/discovery",
    label: "Find companies",
    group: "Find",
    icon: Radar,
    status: "functional",
    purpose: "Submit company websites for research.",
    willShow: [],
    phase: 2,
  },
  {
    href: "/qualification",
    label: "Check fit",
    group: "Find",
    icon: BadgeCheck,
    status: "functional",
    purpose:
      "Review every fit decision against the Stage 1 and Stage 2 rubrics, and override any verdict with a reason.",
    willShow: [
      "Qualified, not qualified and flagged companies side by side",
      "Per-criterion results with the evidence behind each one",
      "Human overrides, stored as feedback on the rubric",
      "The rubric version used for each decision",
    ],
    phase: 3,
  },
  {
    href: "/signals",
    label: "Buying signals",
    group: "Find",
    icon: TrendingUp,
    status: "functional",
    purpose:
      "See which companies show audit readiness, enterprise pressure or security hiring — the signs that certification is urgent.",
    willShow: [
      "Signals grouped by category across all companies",
      "Each signal linked to its source page",
      "Companies with several reinforcing signals surfaced first",
    ],
    phase: 5,
  },
  {
    href: "/research",
    label: "Research Explorer",
    icon: FileSearch,
    status: "planned",
    purpose:
      "Browse every page fetched and every excerpt extracted, so any decision can be traced back to its source.",
    willShow: [
      "Fetched pages per company (homepage, careers, trust, pricing)",
      "Extracted evidence with collection dates",
      "Companies that hit the 4-page limit and why",
    ],
    phase: 4,
  },
  {
    href: "/conversations",
    label: "Conversations",
    group: "Book",
    icon: MessagesSquare,
    status: "functional",
    purpose:
      "After you send a cold email, the reply agent reads the answer, offers times, books the meeting and updates the CRM.",
    willShow: [
      "Every prospect conversation with its stage and the CRM pipeline stage",
      "What the agent saw and did, step by step: replies, how Gemini sorted them, times offered, booking",
      "Conversations handed back to you, and a Take over button",
    ],
    phase: null,
  },
  {
    href: "/meetings",
    label: "Meetings",
    group: "Book",
    icon: CalendarClock,
    status: "functional",
    purpose:
      "Meetings booked with each person: the time first booked, and the new time when the client asks by email to move it.",
    willShow: [
      "Who each meeting is with, and when",
      "Original time and new time side by side",
      "Client emails asking for a delay, read from your reply inbox, waiting for you to accept",
    ],
    phase: null,
  },
  {
    href: "/contacts",
    label: "Contacts",
    group: "Reach out",
    icon: Users,
    status: "functional",
    purpose:
      "Find the right person at each company using the POC hierarchy: Compliance / Security → CTO → CEO.",
    willShow: [
      "Recommended contact per company, with why, responsibilities, evidence and uncertainty",
      "Email status exactly as Hunter.io's verifier reported it (Verified / Invalid / Accept-all / Unknown / Unavailable)",
      "Companies where no suitable contact was found, and reviewer decisions in the audit trail",
    ],
    phase: 6,
  },
  {
    href: "/outreach",
    label: "Emails",
    group: "Reach out",
    icon: MailCheck,
    status: "functional",
    purpose:
      "Read, edit and approve every AI-drafted first email. Nothing is sent until you approve a version and confirm.",
    willShow: [
      "The email queue: every draft with recipient, status and disagreement score",
      "The original AI draft next to your edited version, with real text differences",
      "A transparent disagreement score and the full history of drafts, edits, approvals and sends",
    ],
    phase: 8,
  },
  {
    href: "/wall",
    label: "Live dashboard",
    group: "Reach out",
    icon: Sparkles,
    status: "functional",
    newTab: true,
    purpose: "See everything the agent is doing, on one full screen.",
    willShow: [],
    phase: null,
  },
  {
    href: "/activity",
    label: "Agent Activity",
    icon: Activity,
    status: "planned",
    purpose: "Watch workflow runs live and audit what each step did, when, and with which inputs.",
    willShow: [
      "Live run progress via server-sent events",
      "Per-company step history and errors",
      "Run history for the weekday 8 AM schedule and manual submissions",
    ],
    phase: 8,
  },
  {
    href: "/settings",
    label: "Settings",
    icon: Settings,
    status: "planned",
    purpose:
      "Define the Evidence Map: what counts as enough evidence, the page limit, and the fallback when the limit is hit.",
    willShow: [
      "Stage 1, Stage 2 and POC rubrics (versioned)",
      "Schedule and shortlist size",
      "Integration keys status (Gemini, Hunter.io)",
    ],
    phase: 3,
  },
];

/** The pages a user can work in today, in menu order. */
export const MENU_ITEMS = NAV_ITEMS.filter((n) => n.status === "functional");

export function findNavItem(href: string): NavItem | undefined {
  return NAV_ITEMS.find((n) => n.href === href);
}
