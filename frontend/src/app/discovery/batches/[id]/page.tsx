import { Suspense } from "react";
import { BatchStatusView } from "@/components/discovery/batch-status";
import { LoadingState } from "@/components/live/api-states";

export const metadata = { title: "Discovery batch" };

/** Live-only page: the batch is loaded and polled in the browser. */
export default function BatchPage({ params }: PageProps<"/discovery/batches/[id]">) {
  return (
    <Suspense fallback={<LoadingState label="Loading batch…" />}>
      <BatchStatusView params={params} />
    </Suspense>
  );
}
