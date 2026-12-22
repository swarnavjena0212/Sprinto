import { notFound } from "next/navigation";
import { LiveQualification } from "@/components/live/live-qualification";
import { ModeView } from "@/components/live/mode-view";
import { LiveOnlyNotice } from "@/components/shared/live-only-notice";
import { findNavItem } from "@/lib/navigation";

export const metadata = { title: "Check fit" };

/** Live mode shows real agent results; demo mode explains that AI results exist only in Live Mode. */
export default function QualificationPage() {
  const item = findNavItem("/qualification");
  if (!item) notFound();
  return <ModeView live={<LiveQualification />} demo={<LiveOnlyNotice item={item} />} />;
}
