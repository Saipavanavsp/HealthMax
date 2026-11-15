import type { Metadata } from "next";
import { ModelPerformanceView } from "@/components/ml/model-performance-view";

export const metadata: Metadata = { title: "Model performance" };

export default function Page() {
  return <ModelPerformanceView />;
}
