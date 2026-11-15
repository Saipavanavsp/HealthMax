import type { Metadata } from "next";
import { Suspense } from "react";
import { KnowledgeView } from "@/components/documents/knowledge-view";

export const metadata: Metadata = { title: "Ask your documents" };

export default function Page() {
  // Reads search params (patient, doc), which needs a Suspense boundary.
  return (
    <Suspense fallback={<p className="text-sm text-muted">Loading…</p>}>
      <KnowledgeView />
    </Suspense>
  );
}
