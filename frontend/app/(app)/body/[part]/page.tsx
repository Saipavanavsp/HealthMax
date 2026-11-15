import type { Metadata } from "next";
import { Suspense } from "react";
import { OrganDashboard } from "@/components/body-explorer/organ-dashboard";

export const metadata: Metadata = { title: "Organ dashboard" };

// The part id is read on the client (useParams), which needs a Suspense boundary.
export default function Page() {
  return (
    <Suspense fallback={<p className="text-sm text-muted">Loading…</p>}>
      <OrganDashboard />
    </Suspense>
  );
}