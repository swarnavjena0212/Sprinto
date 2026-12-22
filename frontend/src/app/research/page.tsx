import { notFound } from "next/navigation";
import { PlaceholderPage } from "@/components/shared/placeholder-page";
import { findNavItem } from "@/lib/navigation";

export const metadata = { title: "Research Explorer" };

export default function ResearchPage() {
  const item = findNavItem("/research");
  if (!item) notFound();
  return <PlaceholderPage item={item} />;
}
