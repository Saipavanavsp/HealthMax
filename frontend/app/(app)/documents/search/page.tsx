import type { Metadata } from "next";
import { Suspense } from "react";
import { SearchView } from "@/components/documents/search-view";

export const metadata: Metadata = { title: "Search documents" };

export default function Page() {
  return (
    <Suspense fallback={<p className="text-sm text-muted">Loading…</p>}>
      <SearchView />
    </Suspense>
  );
}
