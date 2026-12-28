import type { Metadata } from "next";
import { DevicesView } from "@/components/devices/devices-view";

export const metadata: Metadata = { title: "My Devices" };

export default function Page() {
  return <DevicesView />;
}
