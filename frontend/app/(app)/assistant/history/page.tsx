import type { Metadata } from "next";
import { HistoryView } from "@/components/agents/history-view";

export const metadata: Metadata = { title: "Conversation history" };

export default function Page() {
  return <HistoryView />;
}
