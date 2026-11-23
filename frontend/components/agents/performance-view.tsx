"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { AgentTabs } from "@/components/agents/agent-tabs";
import { INTENT_LABEL, STEP_LABEL, ms } from "@/components/agents/labels";
import { PageHeader } from "@/components/page-header";
import { Select } from "@/components/ui/form";
import { Panel, Skeleton } from "@/components/ui/panel";
import { agentService } from "@/services/agents";
import type { Intent } from "@/types/agents";

/** Agent Performance: measured from stored runs and traces only (your own workflows; administrators see all,
 *  without content). Offline evaluation results live in backend/app/ml/agent_eval/results. */
export function PerformanceView() {
  const [days, setDays] = useState(30);
  const q = useQuery({ queryKey: ["agent-metrics", "own", days], queryFn: () => agentService.myMetrics(days) });
  const m = q.data;
  return (
    <>
      <PageHeader title="Agent performance" description="How your workflows actually ran: durations, errors, retries, timeouts, tokens, safety outcomes and approval waits. Measured from the recorded traces; nothing is estimated." />
      <AgentTabs />
      <div className="mb-4 flex items-end justify-between gap-3">
        <p className="text-sm text-muted">{m ? (m.scope === "all" ? "All workflows (operational data only)." : "Your workflows only.") : ""}</p>
        <label className="grid gap-1.5 text-sm font-medium">
          Period
          <Select className="w-40" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[7, 30, 90].map((d) => <option key={d} value={d}>Last {d} days</option>)}
          </Select>
        </label>
      </div>
      {!m ? <Skeleton className="h-64" /> : m.runs_total === 0 ? (
        <Panel title="No workflows in this period"><p className="text-sm text-muted">Figures appear after workflows have run.</p></Panel>
      ) : (
        <div className="grid gap-6">
          <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-line bg-line sm:grid-cols-3 lg:grid-cols-6">
            {([
              ["Workflows", String(m.runs_total)],
              ["Typical duration", ms(m.duration_ms_avg)],
              ["Slow (p95)", ms(m.duration_ms_p95)],
              ["Tokens in / out", `${m.tokens.input} / ${m.tokens.output}`],
              ["Statements removed by safety", String(m.safety.statements_removed ?? 0)],
              ["Average approval wait", ms(m.approval_wait_ms_avg)],
            ] as const).map(([label, value]) => (
              <div key={label} className="bg-bg px-4 py-3">
                <dt className="text-xs text-muted">{label}</dt>
                <dd className="mt-1 text-lg font-semibold tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          <div className="grid gap-6 lg:grid-cols-2">
            <Panel title="Agents">
              <Table head={["Agent", "Runs", "Errors", "Average", "p95"]}
                     rows={m.agents.map((a) => [STEP_LABEL[a.agent] ?? a.agent, a.calls, a.errors, ms(a.duration_ms_avg), ms(a.duration_ms_p95)])} />
            </Panel>
            <Panel title="Outcomes">
              <Table head={["Status", "Workflows"]} rows={Object.entries(m.runs_by_status).map(([k, v]) => [k.replace(/_/g, " "), v])} />
              <div className="mt-4">
                <Table head={["Understood as", "Workflows"]} rows={Object.entries(m.runs_by_intent).map(([k, v]) => [INTENT_LABEL[k as Intent] ?? k, v])} />
              </div>
              <p className="mt-3 text-sm text-muted">
                Safety: {Object.entries(m.safety).filter(([k]) => k.startsWith("verdict_")).map(([k, v]) => `${v} ${k.slice(8).replace(/_/g, " ")}`).join(", ") || "no verdicts"}; {m.safety.retries ?? 0} regenerations.
                Approvals: {Object.entries(m.approvals).map(([k, v]) => `${v} ${k}`).join(", ") || "none"}.
              </p>
            </Panel>
          </div>
          <Panel title="Tools" description="Each attempt counts; retries and refusals are listed separately.">
            <Table head={["Tool", "Attempts", "OK", "Retries", "Timeouts", "Errors", "Refused", "Average"]}
                   rows={m.tools.map((t) => [t.tool, t.attempts, t.ok, t.retries, t.timeouts, t.errors, t.denied + t.circuit_open, ms(t.duration_ms_avg)])} code />
          </Panel>
        </div>
      )}
    </>
  );
}

function Table({ head, rows, code = false }: { head: string[]; rows: (string | number)[][]; code?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm tabular-nums">
        <thead className="text-muted">
          <tr className="border-b border-line">{head.map((h, i) => <th key={h} scope="col" className={`py-1.5 pr-3 font-medium ${i ? "text-right" : ""}`}>{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.length === 0 && <tr><td colSpan={head.length} className="py-2 text-muted">No data yet.</td></tr>}
          {rows.map((r) => (
            <tr key={String(r[0])}>
              {r.map((c, i) => <td key={i} className={`py-1.5 pr-3 ${i ? "text-right" : ""}`}>{i === 0 && code ? <code className="text-xs">{c}</code> : c}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
