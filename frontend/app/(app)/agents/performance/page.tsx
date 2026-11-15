import type { Metadata } from "next";
import { PerformanceView } from "@/components/agents/performance-view";

export const metadata: Metadata = { title: "Agent performance" };

export default function Page() {
  return <PerformanceView />;
}
