import { notFound } from "next/navigation";
import { LiveSignalsOverview } from "@/components/live/live-signals-overview";
import { ModeView } from "@/components/live/mode-view";
import { LiveOnlyNotice } from "@/components/shared/live-only-notice";
import { findNavItem } from "@/lib/navigation";

export const metadata = { title: "Buying signals" };

/** Live mode shows real agent results; demo mode explains that AI results exist only in Live Mode. */
export default function SignalsPage() {
  const item = findNavItem("/signals");
  if (!item) notFound();
  return <ModeView live={<LiveSignalsOverview />} demo={<LiveOnlyNotice item={item} />} />;
}
