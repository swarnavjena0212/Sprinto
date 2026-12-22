import { notFound } from "next/navigation";
import { LiveContacts } from "@/components/live/live-contacts";
import { ModeView } from "@/components/live/mode-view";
import { LiveOnlyNotice } from "@/components/shared/live-only-notice";
import { findNavItem } from "@/lib/navigation";

export const metadata = { title: "Contacts" };

/** Live mode shows real discovery results; demo mode does not invent people. */
export default function ContactsPage() {
  const item = findNavItem("/contacts");
  if (!item) notFound();
  return <ModeView live={<LiveContacts />} demo={<LiveOnlyNotice item={item} />} />;
}
