import { notFound } from "next/navigation";
import { ModeView } from "@/components/live/mode-view";
import { LiveMeetings } from "@/components/meetings/live-meetings";
import { LiveOnlyNotice } from "@/components/shared/live-only-notice";
import { findNavItem } from "@/lib/navigation";

export const metadata = { title: "Meetings" };

/** Live mode only: demo mode does not invent meetings. */
export default function MeetingsPage() {
  const item = findNavItem("/meetings");
  if (!item) notFound();
  return <ModeView live={<LiveMeetings />} demo={<LiveOnlyNotice item={item} />} />;
}
