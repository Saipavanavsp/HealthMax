"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { AgentTabs } from "@/components/agents/agent-tabs";
import { ApprovalPanel } from "@/components/agents/approval-panel";
import { ACTION_LABEL } from "@/components/agents/labels";
import { ResultView } from "@/components/agents/result-view";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { formatDateTime } from "@/lib/utils";
import { agentService } from "@/services/agents";
import type { PendingApproval } from "@/types/agents";

/** Human Approval Center: only the requests bound to the signed-in user. The draft shown is the exact content
 *  whose fingerprint the approval is bound to. */
export function ApprovalsView() {
  const q = useQuery({ queryKey: ["agent-approvals"], queryFn: agentService.pendingApprovals, refetchInterval: 15000 });
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <PageHeader
        title="Approvals"
        description="Recording a report in a patient's record or sharing it with someone happens only after the right person approves it here. Requests expire if nobody decides; an expired request is closed, never approved."
      />
      <AgentTabs />
      {q.isLoading && <Skeleton className="h-40" />}
      {q.data?.length === 0 && <EmptyState title="Nothing waits for your approval" />}
      <div className="grid gap-4">
        {q.data?.map((a) => (
          <Panel
            key={a.id}
            title={ACTION_LABEL[a.action] ?? a.action}
            description={`${a.report_title ?? "Report"}. Requested ${formatDateTime(a.requested_at)}; expires ${a.expires_at ? formatDateTime(a.expires_at) : "–"}.`}
            actions={<Button size="sm" variant="secondary" onClick={() => setOpen(open === a.run_id ? null : a.run_id)} aria-expanded={open === a.run_id}>{open === a.run_id ? "Hide" : "Review"}</Button>}
          >
            <p className="text-sm text-muted">{a.reason}</p>
            {open === a.run_id && <Review approval={a} onClose={() => setOpen(null)} />}
          </Panel>
        ))}
      </div>
    </>
  );
}

function Review({ approval, onClose }: { approval: PendingApproval; onClose: () => void }) {
  const qc = useQueryClient();
  const run = useQuery({ queryKey: ["agent-run", approval.run_id], queryFn: () => agentService.run(approval.run_id) });
  if (run.isLoading) return <Skeleton className="mt-4 h-60" />;
  if (!run.data) return null;
  return (
    <div className="mt-4 grid gap-4">
      {run.data.result && <ResultView result={run.data.result} draft />}
      {run.data.approval && (
        <ApprovalPanel
          runId={run.data.id}
          approval={run.data.approval}
          onDone={(r) => {
            qc.setQueryData(["agent-run", r.id], r);
            void qc.invalidateQueries({ queryKey: ["agent-approvals"] });
            void qc.invalidateQueries({ queryKey: ["agent-runs"] });
            onClose();
          }}
        />
      )}
      <p className="text-sm"><Link href={`/agents/runs/${run.data.id}`} className="text-trace hover:underline">Open the full workflow and trace</Link></p>
    </div>
  );
}
