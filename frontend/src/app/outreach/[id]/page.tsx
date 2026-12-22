import { Suspense } from "react";
import { ReviewWorkspace } from "@/components/outreach/review-workspace";

export const metadata = { title: "Review email" };

async function Workspace({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ReviewWorkspace id={id} />;
}

/** The route param is read inside <Suspense> (Next.js 16 Cache Components). */
export default function ReviewEmailPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense
      fallback={<div className="h-64 animate-pulse rounded-[24px] bg-white/60" aria-busy="true" />}
    >
      <Workspace params={params} />
    </Suspense>
  );
}
