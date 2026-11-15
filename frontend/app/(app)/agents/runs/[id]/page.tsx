import type { Metadata } from "next";
import { Suspense } from "react";
import { RunDetailPage } from "@/components/agents/run-detail-view";

export const metadata: Metadata = { title: "Execution trace" };

export default function Page() {
  // The view reads the run id with useParams on the client.
  return (
    <Suspense fallback={<p className="text-sm text-muted">Loading…</p>}>
      <RunDetailPage />
    </Suspense>
  );
}
