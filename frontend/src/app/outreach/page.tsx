import { notFound } from "next/navigation";
import { ModeView } from "@/components/live/mode-view";
import { LiveOutreach } from "@/components/outreach/live-outreach";
import { LiveOnlyNotice } from "@/components/shared/live-only-notice";
import { findNavItem } from "@/lib/navigation";

export const metadata = { title: "Emails" };

/** Live mode only: demo mode does not invent AI emails. */
export default function OutreachPage() {
  const item = findNavItem("/outreach");
  if (!item) notFound();
  return <ModeView live={<LiveOutreach />} demo={<LiveOnlyNotice item={item} />} />;
}
