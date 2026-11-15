import type { Metadata } from "next";
import { CareView } from "@/components/care/care-view";

export const metadata: Metadata = { title: "Care centre" };

export default function Page() {
  return <CareView />;
}
