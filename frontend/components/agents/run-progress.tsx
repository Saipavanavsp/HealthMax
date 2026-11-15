"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, Circle, CircleDashed, Loader2, PauseCircle, X } from "lucide-react";
import { STEP_LABEL, isActive } from "@/components/agents/labels";
import { useLive } from "@/components/providers/live-provider";
import { cn } from "@/lib/utils";
import { agentService } from "@/services/agents";
import type { AgentRunStatus, StepState } from "@/types/agents";

const PARALLEL = new Set(["monitoring", "ml", "document", "research"]);

function icon(status: string) {
  if (status === "ok") return { Icon: Check, cls: "text-trace" };
  if (status === "running") return { Icon: Loader2, cls: "animate-spin text-trace" };
  if (status === "waiting") return { Icon: PauseCircle, cls: "text-warn" };
  if (status === "error" || status === "rejected") return { Icon: X, cls: "text-danger" };
  if (status === "skipped" || status === "cancelled") return { Icon: CircleDashed, cls: "text-muted" };
  return { Icon: Circle, cls: "text-line" };
}

/** Live step states read from the execution trace (GET /runs/{id}/status). Nothing is animated that did not happen:
 *  a step shows as running only while its trace event is open. */
export function RunProgress({ runId, status }: { runId: string; status: AgentRunStatus }) {
  const { status: live } = useLive();
  const q = useQuery({
    queryKey: ["agent-status", runId],
    queryFn: () => agentService.status(runId),
    // Live step events refresh this immediately; polling is only the fallback when the stream is down.
    refetchInterval: isActive(status) ? (live === "live" ? 5000 : 1000) : false,
  });
  if (!q.data) return null;
  const steps = q.data.agents;
  const parallel = steps.filter((s) => PARALLEL.has(s.agent));
  const before = steps.filter((s) => ["authorize", "classify_intent", "plan"].includes(s.agent));
  const after = steps.filter((s) => !PARALLEL.has(s.agent) && !before.includes(s));
  return (
    <ol className="grid gap-1 text-sm" aria-label="Workflow steps" aria-live="polite">
      {before.map((s) => <Step key={s.agent} s={s} />)}
      {parallel.length > 0 && (
        <li>
          <p className="py-1 text-xs text-muted">{parallel.length > 1 ? "In parallel" : "Data agent"}</p>
          <ol className="grid gap-1 border-l-2 border-line pl-3">{parallel.map((s) => <Step key={s.agent} s={s} />)}</ol>
        </li>
      )}
      {after.map((s) => <Step key={s.agent} s={s} />)}
    </ol>
  );
}

function Step({ s }: { s: StepState }) {
  const { Icon, cls } = icon(s.status);
  return (
    <li className="flex items-center gap-2">
      <Icon className={cn("size-4 shrink-0", cls)} aria-hidden />
      <span className={cn(s.status === "pending" && "text-muted")}>{STEP_LABEL[s.agent] ?? s.agent}</span>
      <span className="sr-only">: {s.status}</span>
      {s.duration_ms !== null && <span className="ml-auto text-xs tabular-nums text-muted">{s.duration_ms} ms</span>}
      {s.error_type && <span className="text-xs text-danger">{s.error_type.replace(/_/g, " ")}</span>}
    </li>
  );
}
