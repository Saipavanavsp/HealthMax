"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ApprovalPanel } from "@/components/agents/approval-panel";
import { INTENT_LABEL, RUN_STATUS, STEP_LABEL, isActive, ms, runTitle } from "@/components/agents/labels";
import { ResultView, SafetyPanel } from "@/components/agents/result-view";
import { RunProgress } from "@/components/agents/run-progress";
import { TracePanel } from "@/components/agents/trace-view";
import { PageHeader } from "@/components/page-header";
import { useLive } from "@/components/providers/live-provider";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/form";
import { Badge, Panel, Skeleton } from "@/components/ui/panel";
import { formatDateTime } from "@/lib/utils";
import { agentService } from "@/services/agents";
import type { AgentRun } from "@/types/agents";

const OUTCOME_TEXT: Partial<Record<AgentRun["status"], string>> = {
  rejected: "The approver did not approve this action, so nothing was recorded or shared.",
  blocked: "The safety agent rejected the result, so nothing was delivered.",
  expired: "The approval request expired without a decision. Nothing was recorded or shared.",
  cancelled: "This workflow was cancelled.",
};

/** One workflow: live steps, the bound approval, the released (or draft) result, the safety verdict and the trace. */
export function RunDetail({ id, compact = false }: { id: string; compact?: boolean }) {
  const qc = useQueryClient();
  const { status: live } = useLive();
  const q = useQuery({
    queryKey: ["agent-run", id],
    queryFn: () => agentService.run(id),
    refetchInterval: (query) => (query.state.data && isActive(query.state.data.status) ? (live === "live" ? 6000 : 1500) : false),
  });
  const trace = useQuery({
    queryKey: ["agent-trace", id, q.data?.status, q.data?.updated_at],
    queryFn: () => agentService.trace(id),
    enabled: !compact && !!q.data,
  });
  const refresh = (run: AgentRun) => {
    qc.setQueryData(["agent-run", id], run);
    void qc.invalidateQueries({ queryKey: ["agent-runs"] });
    void qc.invalidateQueries({ queryKey: ["agent-approvals"] });
    void qc.invalidateQueries({ queryKey: ["agent-status", id] });
  };
  const cancel = useMutation({ mutationFn: () => agentService.cancel(id), onSuccess: refresh });
  const resume = useMutation({ mutationFn: () => agentService.resume(id), onSuccess: refresh });
  if (q.isLoading) return <Skeleton className="h-96" />;
  if (!q.data) return <FormError message="This workflow could not be loaded." />;
  const run = q.data;
  const st = RUN_STATUS[run.status];
  return (
    <div className="grid gap-6">
      <Panel
        title={compact ? (run.intent ? INTENT_LABEL[run.intent] : "Workflow") : "Workflow"}
        description={`Started ${formatDateTime(run.created_at)}${run.duration_ms !== null ? `, took ${ms(run.duration_ms)}` : ""}.`}
        actions={
          <div className="flex items-center gap-2">
            <Badge tone={st.tone}>{st.label}</Badge>
            {run.can_cancel && <Button size="sm" variant="ghost" loading={cancel.isPending} onClick={() => cancel.mutate()}>Cancel</Button>}
            {run.can_resume && <Button size="sm" variant="secondary" loading={resume.isPending} onClick={() => resume.mutate()}>Resume</Button>}
          </div>
        }
      >
        <div className="grid gap-4 md:grid-cols-[1fr_16rem]">
          <dl className="grid content-start gap-x-4 gap-y-1 text-sm sm:grid-cols-[auto_1fr]">
            <dt className="text-muted">Request</dt>
            <dd>{runTitle(run)}</dd>
            <dt className="text-muted">Understood as</dt>
            <dd>{run.intent ? INTENT_LABEL[run.intent] : "–"}</dd>
            <dt className="text-muted">Agents used</dt>
            <dd>{run.route.length ? run.route.map((a) => STEP_LABEL[a] ?? a).join(", ") : "None needed"}</dd>
            {run.retry_count > 0 && (<><dt className="text-muted">Regenerated</dt><dd>{run.retry_count} time(s) after the safety check</dd></>)}
            <dt className="text-muted">Language model</dt>
            <dd>{run.llm_model ? `${run.llm_model} (${run.input_tokens + run.output_tokens} tokens)` : "Not used"}</dd>
          </dl>
          <RunProgress runId={run.id} status={run.status} />
        </div>
        {run.status === "failed" && (
          <p className="mt-4 text-sm text-danger">{run.error ?? "The workflow failed."}{run.can_resume && " You can resume it from where it stopped."}</p>
        )}
        {OUTCOME_TEXT[run.status] && <p className="mt-4 text-sm">{OUTCOME_TEXT[run.status]}</p>}
        {run.stalled && <p className="mt-4 text-sm text-warn">This workflow has not made progress for a while. You can resume it.</p>}
        {compact && <p className="mt-4 text-sm"><Link href={`/agents/runs/${run.id}`} className="font-medium text-trace hover:underline">Open the execution trace</Link></p>}
        <FormError message={cancel.error?.message ?? resume.error?.message ?? null} />
      </Panel>

      {run.status === "awaiting_approval" && run.approval && <ApprovalPanel runId={run.id} approval={run.approval} onDone={refresh} />}
      {run.result && <ResultView result={run.result} draft={run.is_draft} />}
      {run.safety && <SafetyPanel safety={run.safety} />}
      {!compact && trace.data && <TracePanel trace={trace.data} />}
    </div>
  );
}

export function RunDetailPage() {
  const { id } = useParams<{ id: string }>();
  return (
    <>
      <PageHeader title="Execution trace" description="What each agent did, which tools it called, how long each step took and what the safety agent decided. Traces hold names, timings and codes, never the content of your records." />
      <p className="mb-4 text-sm"><Link href="/agents" className="text-trace hover:underline">All workflows</Link></p>
      <RunDetail id={id} />
    </>
  );
}
