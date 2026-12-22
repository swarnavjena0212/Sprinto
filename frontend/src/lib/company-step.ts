import type {
  ApiCompanyDetail as Company,
  AssessmentSummary,
  DraftQueueItem,
} from "@/lib/api/types";

/** The tabs of a company page, in the order the work happens. */
export type CompanyTab = "research" | "fit" | "signals" | "contacts" | "email" | "details";

export interface CompanyStep {
  tab: CompanyTab;
  /** What to do next, as an instruction. Null when nothing is waiting for the user. */
  title: string | null;
  hint: string;
  /** Set when the step happens on another page. */
  link?: { href: string; label: string };
}

/**
 * The one thing to do next for a company. Checked from the furthest point back, because an email
 * can be written before every earlier step is finished.
 */
export function nextStep(
  c: Company,
  assessments: AssessmentSummary[],
  drafts: DraftQueueItem[],
  hasContact: boolean,
): CompanyStep {
  const open = drafts.find((d) => d.status !== "sent" && d.status !== "rejected");
  if (open)
    return {
      tab: "email",
      title: "Read the email and send it",
      hint: `A draft to ${open.contact_name} is waiting for you.`,
      link: { href: `/outreach/${open.id}`, label: "Open email" },
    };
  if (drafts.some((d) => d.status === "sent"))
    return {
      tab: "email",
      title: null,
      hint: "Email sent. Follow the reply in Conversations.",
      link: { href: "/conversations", label: "Open conversations" },
    };
  if (c.workflow_status === "rejected" || c.workflow_status === "archived")
    return { tab: "fit", title: null, hint: "This company is closed. Nothing to do." };
  if (c.workflow_status === "queued" || c.workflow_status === "researching")
    return {
      tab: "research",
      title: null,
      hint: "The website is being read. This takes a moment.",
    };
  if (hasContact)
    return {
      tab: "email",
      title: "Write the first email",
      hint: "The AI drafts it. You edit it before anything is sent.",
    };
  if (!c.last_researched_at || c.workflow_status === "new")
    return {
      tab: "research",
      title: "Research the website",
      hint: "We have not been able to read this company's website yet.",
      link: { href: "/discovery", label: "Find companies" },
    };
  if (!assessments.length)
    return {
      tab: "fit",
      title: "Check if it's a fit",
      hint: "The AI compares it with Sprinto's ideal customer.",
    };
  if (assessments[0].qualification_status !== "qualified")
    return {
      tab: "fit",
      title: "Review the fit result",
      hint: "The AI did not mark it as qualified. The decision is yours.",
    };
  return {
    tab: "contacts",
    title: "Find who to talk to",
    hint: "The AI looks for the right person at this company.",
  };
}
