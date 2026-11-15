import type { Metadata } from "next";
import { ModelEvaluationView } from "@/components/ml/model-evaluation-view";

export const metadata: Metadata = { title: "Model evaluation" };

export default function Page() {
  return <ModelEvaluationView />;
}
