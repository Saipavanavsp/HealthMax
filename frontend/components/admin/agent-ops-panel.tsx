"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { INTENT_LABEL, RUN_STATUS, STEP_LABEL, ms } from "@/components/agents/labels";
import { TracePanel } from "@/components/agents/trace-view";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/form";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { formatDateTime } from "@/lib/utils";
import { agentService } from "@/services/agents";

/** Agent observability for administrators: reliability, latency, retries, tokens, approvals. No patient content. */
export function AgentOpsPanel() {
  const [days, setDays] = useState(7);
  const [trace, setTrace] = useState<string | null>(null);
  const m = useQuery({ queryKey: ["admin", "agent-metrics", days], queryFn: () => agentService.metrics(days) });
  const runs = useQuery({ queryKey: ["admin", "agent-runs"], queryFn: () => agentService.opsRuns() });
  const tr = useQuery({ queryKey: ["admin", "agent-trace", trace], queryFn: () => agentService.opsTrace(trace!), enabled: !!trace });

  return (
    <Panel
      title="AI workflow operations"
      description="Reliability and cost of the agent workflows. Shows names, statuses, timings and counts only, never patient data or workflow content."
      actions={
        <label className="flex items-center gap-2 text-sm">
          Period
          <Select className="w-32" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[1, 7, 30, 90].map((d) => <option key={d} value={d}>{d === 1 ? "Last day" : `Last ${d} days`}</option>)}
          </Select>
        </label>
      }
    >
      {!m.data ? (
        <Skeleton className="h-24" />
      ) : (
        <div className="grid gap-5">
          <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-line bg-line sm:grid-cols-3 lg:grid-cols-6">
            {([
              ["Workflows", String(m.data.runs_total)],
              ["Completed", String(m.data.runs_by_status.completed ?? 0)],
              ["Blocked or failed", String((m.data.runs_by_status.failed ?? 0) + (m.data.runs_by_status.blocked ?? 0))],
              ["Waiting for approval", String(m.data.runs_by_status.awaiting_approval ?? 0)],
              ["Typical / slow (p95)", `${ms(m.data.duration_ms_avg)} / ${ms(m.data.duration_ms_p95)}`],
              ["LLM tokens in / out", `${m.data.tokens.input} / ${m.data.tokens.output}`],
            ] as const).map(([label, value]) => (
              <div key={label} className="bg-bg px-4 py-3">
                <dt className="text-xs text-muted">{label}</dt>
                <dd className="mt-1 text-lg font-semibold tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          <div className="grid gap-5 lg:grid-cols-2">
            <OpsTable
              caption="Agents"
              head={["Agent", "Runs", "Errors", "Avg", "p95"]}
              rows={m.data.agents.map((a) => [STEP_LABEL[a.agent] ?? a.agent, a.calls, a.errors, ms(a.duration_ms_avg), ms(a.duration_ms_p95)])}
            />
            <OpsTable
              caption="Tools"
              head={["Tool", "Attempts", "Retries", "Timeouts", "Refused", "Errors", "Avg"]}
              rows={m.data.tools.map((t) => [t.tool, t.attempts, t.retries, t.timeouts, t.denied + t.circuit_open, t.errors, ms(t.duration_ms_avg)])}
            />
          </div>
          <p className="text-sm text-muted">
            Approvals: {Object.entries(m.data.approvals).map(([k, v]) => `${v} ${k}`).join(", ") || "none"}
            {m.data.approval_wait_ms_avg !== null && `; average wait ${ms(m.data.approval_wait_ms_avg)}`}. Safety:{" "}
            {m.data.safety.statements_removed ?? 0} statements removed, {m.data.safety.verdict_rejected ?? 0} results rejected,{" "}
            {m.data.safety.urgent_flags ?? 0} urgent-language flags.
          </p>
        </div>
      )}

      <h3 className="mb-2 mt-6 text-sm font-semibold">Recent workflows</h3>
      {runs.data?.items.length === 0 && <EmptyState title="No workflows have run yet" />}
      {runs.data && runs.data.items.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm tabular-nums">
            <thead className="text-muted">
              <tr className="border-b border-line">
                {["Started", "Understood as", "Requested by", "Status", "Time", "Steps", "Retries", "Timeouts", ""].map((h) => (
                  <th key={h} scope="col" className="py-2 pr-3 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {runs.data.items.map((r) => (
                <tr key={r.id}>
                  <td className="py-1.5 pr-3">{formatDateTime(r.created_at)}</td>
                  <td className="py-1.5 pr-3">{r.intent ? INTENT_LABEL[r.intent] : r.task.replace(/_/g, " ")}</td>
                  <td className="py-1.5 pr-3">{r.requester_role.replace(/_/g, " ")}</td>
                  <td className="py-1.5 pr-3"><Badge tone={RUN_STATUS[r.status].tone}>{RUN_STATUS[r.status].label}</Badge></td>
                  <td className="py-1.5 pr-3">{ms(r.duration_ms)}</td>
                  <td className="py-1.5 pr-3">{r.steps}</td>
                  <td className="py-1.5 pr-3">{r.retries}</td>
                  <td className="py-1.5 pr-3">{r.timeouts}</td>
                  <td className="py-1.5"><Button size="sm" variant="ghost" onClick={() => setTrace(r.id)} aria-pressed={trace === r.id}>Trace</Button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {trace && tr.data && <div className="mt-4"><TracePanel trace={tr.data} /></div>}
    </Panel>
  );
}

function OpsTable({ caption, head, rows }: { caption: string; head: string[]; rows: (string | number)[][] }) {
  return (
    <table className="w-full text-left text-sm tabular-nums">
      <caption className="mb-1 text-left text-sm font-semibold">{caption}</caption>
      <thead className="text-muted">
        <tr className="border-b border-line">
          {head.map((h, i) => <th key={h} scope="col" className={`py-1.5 pr-3 font-medium ${i ? "text-right" : ""}`}>{h}</th>)}
        </tr>
      </thead>
      <tbody className="divide-y divide-line">
        {rows.length === 0 && <tr><td colSpan={head.length} className="py-2 text-muted">No data yet.</td></tr>}
        {rows.map((r) => (
          <tr key={String(r[0])}>
            {r.map((c, i) => <td key={i} className={`py-1.5 pr-3 ${i ? "text-right" : ""}`}>{i === 0 && caption === "Tools" ? <code className="text-xs">{c}</code> : c}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
