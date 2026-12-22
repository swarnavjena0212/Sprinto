import { notFound } from "next/navigation";
import { PlaceholderPage } from "@/components/shared/placeholder-page";
import { findNavItem } from "@/lib/navigation";

export const metadata = { title: "Settings" };

export default function SettingsPage() {
  const item = findNavItem("/settings");
  if (!item) notFound();
  return <PlaceholderPage item={item} />;
}
