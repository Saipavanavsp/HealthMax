import type { Metadata } from "next";
import { Suspense } from "react";
import { ActivityView } from "@/components/ml/activity-view";

export const metadata: Metadata = { title: "Activity recognition" };

export default function Page() {
  // Reads ?patient= via useSearchParams, which needs a Suspense boundary.
  return (
    <Suspense fallback={<p className="text-sm text-muted">Loading…</p>}>
      <ActivityView />
    </Suspense>
  );
}
