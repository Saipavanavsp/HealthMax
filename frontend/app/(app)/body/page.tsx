import type { Metadata } from "next";
import { BodyExplorer } from "@/components/body-explorer/body-explorer";
import { BodyIndex } from "@/components/body-explorer/organ-dashboard";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Body explorer" };

export default function Page() {
  return (
    <>
      <PageHeader
        title="Body explorer"
        description="Rotate the model and choose a part to see the readings linked to it, or open a part's own page for its trends, reports and the models that analyse it. Informational only, not a medical diagnosis."
      />
      <div className="grid gap-8">
        <BodyExplorer />
        <section aria-labelledby="all-parts">
          <h2 id="all-parts" className="type-title mb-3 text-2xl">All body parts</h2>
          <BodyIndex />
        </section>
      </div>
    </>
  );
}
