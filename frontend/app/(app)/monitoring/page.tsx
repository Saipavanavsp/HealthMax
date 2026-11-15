import type { Metadata } from "next";
import { Suspense } from "react";
import { MonitoringView } from "@/components/monitoring/monitoring-view";

export const metadata: Metadata = { title: "Health monitoring" };

export default function MonitoringPage() {
  // MonitoringView reads search params (patient, metric), which requires a Suspense boundary.
  return (
    <Suspense fallback={<p className="text-sm text-muted">Loading…</p>}>
      <MonitoringView />
    </Suspense>
  );
}
