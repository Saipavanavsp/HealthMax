import type { Metadata } from "next";
import { Suspense } from "react";
import { FallView } from "@/components/ml/fall-view";

export const metadata: Metadata = { title: "Fall-like events" };

export default function Page() {
  // Reads ?patient= via useSearchParams, which needs a Suspense boundary.
  return (
    <Suspense fallback={<p className="text-sm text-muted">Loading…</p>}>
      <FallView />
    </Suspense>
  );
}
