"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { AgentTabs } from "@/components/agents/agent-tabs";
import { INTENT_LABEL, RUN_STATUS, isActive, ms, runTitle } from "@/components/agents/labels";
import { PageHeader } from "@/components/page-header";
import { PatientPicker, usePatientScope } from "@/components/patient-scope";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/form";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { formatDateTime } from "@/lib/utils";
import { agentService } from "@/services/agents";
import type { AgentRunStatus } from "@/types/agents";

const STATUSES = Object.keys(RUN_STATUS) as AgentRunStatus[];

/** Agent Workflow Dashboard: the user's own workflows with their real statuses, and what each agent can do now. */
export function DashboardView() {
  const scope = usePatientScope();
  const [status, setStatus] = useState<AgentRunStatus | "">("");
  const [page, setPage] = useState(1);
  const runs = useQuery({
    queryKey: ["agent-runs", "dashboard", scope.patientId, status, page],
    queryFn: () => agentService.runs({ patientId: scope.isPatient ? null : scope.patientId, status: status || null, page }),
    enabled: scope.ready,
    refetchInterval: (q) => (q.state.data?.items.some((r) => isActive(r.status)) ? 2000 : false),
  });
  const metrics = useQuery({ queryKey: ["agent-metrics", "own", 30], queryFn: () => agentService.myMetrics(30) });
  const available = useQuery({ queryKey: ["agents-available"], queryFn: agentService.available });
  const pending = useQuery({ queryKey: ["agent-approvals"], queryFn: agentService.pendingApprovals });
  if (!scope.user) return null;
  const pages = runs.data ? Math.max(1, Math.ceil(runs.data.total / runs.data.page_size)) : 1;
  const m = metrics.data;

  return (
    <>
      <PageHeader title="Agent workflows" description="Every workflow you started, what it was understood as, which agents ran and how it ended." />
      <AgentTabs />
      {pending.data && pending.data.length > 0 && (
        <p className="mb-6 rounded-xl border border-warn/50 bg-warn/5 px-4 py-3 text-sm">
          {pending.data.length} {pending.data.length === 1 ? "request waits" : "requests wait"} for your approval.{" "}
          <Link href="/agents/approvals" className="font-medium text-trace hover:underline">Review them</Link>
        </p>
      )}
      {m && (
        <dl className="mb-6 grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-line bg-line sm:grid-cols-4">
          {([
            ["Workflows, last 30 days", String(m.runs_total)],
            ["Completed", String(m.runs_by_status.completed ?? 0)],
            ["Waiting for approval", String(m.runs_by_status.awaiting_approval ?? 0)],
            ["Blocked or failed", String((m.runs_by_status.blocked ?? 0) + (m.runs_by_status.failed ?? 0))],
          ] as const).map(([label, value]) => (
            <div key={label} className="bg-bg px-4 py-3">
              <dt className="text-xs text-muted">{label}</dt>
              <dd className="mt-1 text-xl font-semibold tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
      )}
      <div className="grid gap-6 xl:grid-cols-[1fr_22rem]">
        <Panel
          title="Workflows"
          actions={
            <div className="flex flex-wrap items-end gap-3">
              {!scope.isPatient && scope.patients.length > 0 && <PatientPicker patients={scope.patients} value={scope.patientId} />}
              <label className="grid gap-1.5 text-sm font-medium">
                Status
                <Select className="w-48" value={status} onChange={(e) => { setStatus(e.target.value as AgentRunStatus | ""); setPage(1); }}>
                  <option value="">All</option>
                  {STATUSES.map((s) => <option key={s} value={s}>{RUN_STATUS[s].label}</option>)}
                </Select>
              </label>
            </div>
          }
        >
          {runs.isLoading && <Skeleton className="h-40" />}
          {runs.data?.items.length === 0 && (
            <EmptyState title="No workflows yet"><Link href="/assistant" className="text-trace hover:underline">Ask the AI assistant</Link> or <Link href="/reports" className="text-trace hover:underline">generate a report</Link>.</EmptyState>
          )}
          {runs.data && runs.data.items.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-muted">
                  <tr className="border-b border-line">
                    {["Request", "Understood as", "Status", "Started", "Time"].map((h) => <th key={h} scope="col" className="py-2 pr-3 font-medium">{h}</th>)}
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {runs.data.items.map((r) => (
                    <tr key={r.id}>
                      <td className="max-w-xs py-2 pr-3"><Link href={`/agents/runs/${r.id}`} className="line-clamp-2 font-medium text-trace hover:underline">{runTitle(r)}</Link></td>
                      <td className="py-2 pr-3">{r.intent ? INTENT_LABEL[r.intent] : "–"}</td>
                      <td className="py-2 pr-3"><Badge tone={RUN_STATUS[r.status].tone}>{RUN_STATUS[r.status].label}</Badge></td>
                      <td className="py-2 pr-3 whitespace-nowrap">{formatDateTime(r.created_at)}</td>
                      <td className="py-2 pr-3 tabular-nums">{ms(r.duration_ms)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {pages > 1 && (
            <div className="mt-3 flex items-center gap-2 text-sm">
              <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
              <span>Page {page} of {pages}</span>
              <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
            </div>
          )}
        </Panel>
        <Panel title="Agents" description={available.data?.llm.configured ? `Language model: ${available.data.llm.model} (${available.data.llm.external ? "external" : "local"}).` : "No language model configured."}>
          {!available.data ? <Skeleton className="h-40" /> : (
            <ul className="grid gap-3 text-sm">
              {available.data.agents.map((a) => (
                <li key={a.name}>
                  <p className="flex items-center justify-between gap-2 font-medium">
                    {a.title}
                    <Badge tone={a.status === "available" ? "ok" : a.status === "limited" ? "warn" : "danger"}>
                      {a.status === "available" ? "Available" : a.status === "limited" ? "Limited" : "Unavailable"}
                    </Badge>
                  </p>
                  <p className="text-muted">{a.description}</p>
                  {a.notes.map((n) => <p key={n} className="text-xs text-warn">{n}</p>)}
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </>
  );
}
