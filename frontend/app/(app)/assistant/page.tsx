import type { Metadata } from "next";
import { Suspense } from "react";
import { AssistantView } from "@/components/agents/assistant-view";

export const metadata: Metadata = { title: "AI assistant" };

export default function Page() {
  // Reads ?conversation= and ?patient= via useSearchParams, which needs a Suspense boundary.
  return (
    <Suspense fallback={<p className="text-sm text-muted">Loading…</p>}>
      <AssistantView />
    </Suspense>
  );
}
