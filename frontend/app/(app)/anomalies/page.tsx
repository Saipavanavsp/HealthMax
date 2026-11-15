import type { Metadata } from "next";
import { Suspense } from "react";
import { AnomalyView } from "@/components/ml/anomaly-view";

export const metadata: Metadata = { title: "Unusual changes" };

export default function Page() {
  // Reads ?patient= via useSearchParams, which needs a Suspense boundary.
  return (
    <Suspense fallback={<p className="text-sm text-muted">Loading…</p>}>
      <AnomalyView />
    </Suspense>
  );
}
