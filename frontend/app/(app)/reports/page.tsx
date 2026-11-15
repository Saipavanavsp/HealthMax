import type { Metadata } from "next";
import { Suspense } from "react";
import { ReportsView } from "@/components/agents/reports-view";

export const metadata: Metadata = { title: "Reports" };

export default function Page() {
  // Reads ?report= and ?patient= via useSearchParams, which needs a Suspense boundary.
  return (
    <Suspense fallback={<p className="text-sm text-muted">Loading…</p>}>
      <ReportsView />
    </Suspense>
  );
}
