import type { Metadata } from "next";
import { BodyIndex } from "@/components/body-explorer/organ-dashboard";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Body and organs" };

export default function Page() {
  return (
    <>
      <PageHeader
        title="Body and organs"
        description="Open a part to see its readings, trends, reports and the models that analyse it. Informational only, not a medical diagnosis."
      />
      <BodyIndex />
    </>
  );
}