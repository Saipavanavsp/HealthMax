import type { Metadata } from "next";
import { Suspense } from "react";
import { DashboardView } from "@/components/agents/dashboard-view";

export const metadata: Metadata = { title: "Agent workflows" };

export default function Page() {
  // Reads ?patient= via useSearchParams, which needs a Suspense boundary.
  return (
    <Suspense fallback={<p className="text-sm text-muted">Loading…</p>}>
      <DashboardView />
    </Suspense>
  );
}
