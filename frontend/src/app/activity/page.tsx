import { notFound } from "next/navigation";
import { PlaceholderPage } from "@/components/shared/placeholder-page";
import { findNavItem } from "@/lib/navigation";

export const metadata = { title: "Agent Activity" };

export default function ActivityPage() {
  const item = findNavItem("/activity");
  if (!item) notFound();
  return <PlaceholderPage item={item} />;
}
