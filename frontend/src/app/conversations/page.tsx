import { notFound } from "next/navigation";
import { LiveConversations } from "@/components/agent/live-conversations";
import { ModeView } from "@/components/live/mode-view";
import { LiveOnlyNotice } from "@/components/shared/live-only-notice";
import { findNavItem } from "@/lib/navigation";

export const metadata = { title: "Conversations" };

/** Live mode only: the reply agent works on real sends. */
export default function ConversationsPage() {
  const item = findNavItem("/conversations");
  if (!item) notFound();
  return <ModeView live={<LiveConversations />} demo={<LiveOnlyNotice item={item} />} />;
}
