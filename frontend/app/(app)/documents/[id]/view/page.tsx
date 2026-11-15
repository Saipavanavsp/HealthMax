import type { Metadata } from "next";
import { Suspense } from "react";
import { DocumentViewer } from "@/components/documents/document-viewer";

export const metadata: Metadata = { title: "Document viewer" };

export default function Page() {
  // The viewer reads the document id, ?page and ?source with client hooks, which need a Suspense boundary.
  return (
    <Suspense fallback={<p className="text-sm text-muted">Loading…</p>}>
      <DocumentViewer />
    </Suspense>
  );
}
