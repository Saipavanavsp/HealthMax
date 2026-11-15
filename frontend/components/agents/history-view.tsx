"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { formatDateTime } from "@/lib/utils";
import { agentService } from "@/services/agents";

export function HistoryView() {
  const [page, setPage] = useState(1);
  const q = useQuery({ queryKey: ["agent-conversations", page], queryFn: () => agentService.conversations(page) });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1;
  return (
    <>
      <PageHeader title="Conversation history" description="Your conversations with the AI assistant. Each one keeps its requests, the agents that ran and the checked results." />
      <p className="mb-4 text-sm"><Link href="/assistant" className="text-trace hover:underline">Back to the assistant</Link></p>
      <Panel title="Conversations">
        {q.isLoading && <Skeleton className="h-32" />}
        {q.data?.items.length === 0 && <EmptyState title="No conversations yet"><Link href="/assistant" className="text-trace hover:underline">Ask the assistant something</Link>.</EmptyState>}
        <ul className="divide-y divide-line">
          {q.data?.items.map((c) => (
            <li key={c.conversation_id}>
              <Link href={`/assistant?conversation=${c.conversation_id}`} className="grid gap-0.5 px-1 py-3 hover:bg-surface sm:grid-cols-[1fr_auto] sm:items-center">
                <span className="truncate font-medium">{c.first_request ?? "Conversation"}</span>
                <span className="text-xs text-muted">{c.runs} {c.runs === 1 ? "request" : "requests"}, last {formatDateTime(c.last_at)}</span>
              </Link>
            </li>
          ))}
        </ul>
        {pages > 1 && (
          <div className="mt-3 flex items-center gap-2 text-sm">
            <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <span>Page {page} of {pages}</span>
            <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
        )}
      </Panel>
    </>
  );
}
