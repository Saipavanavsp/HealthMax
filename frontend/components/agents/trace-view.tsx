"use client";

import { STEP_LABEL, ms } from "@/components/agents/labels";
import { Panel } from "@/components/ui/panel";
import { cn } from "@/lib/utils";
import type { AgentRunEvent, AgentToolExecution, AgentTrace } from "@/types/agents";

const t = (iso: string) => new Date(iso).getTime();

interface Row {
  key: string;
  label: string;
  sub?: boolean;
  start: number;
  end: number;
  status: string;
  detail: string;
}

/** Gantt-style timeline from the recorded start and finish times (agents, with their tool calls underneath).
 *  Overlapping bars are agents that really ran at the same time. The table below holds the same data. */
export function TraceTimeline({ trace }: { trace: AgentTrace }) {
  const agents = trace.events.filter((e) => e.kind === "agent" || e.kind === "router" || e.kind === "approval");
  if (agents.length === 0) return null;
  const rows: Row[] = [];
  for (const e of agents) {
    const start = t(e.started_at);
    const end = e.finished_at ? t(e.finished_at) : start + e.duration_ms;
    rows.push({ key: `e${e.seq}`, label: STEP_LABEL[e.kind === "agent" ? e.agent : e.name] ?? e.name, start, end, status: e.status,
                detail: `${e.status}${e.error_type ? ` (${e.error_type})` : ""}, ${ms(end - start)}` });
    if (e.kind === "agent") {
      for (const x of trace.tool_executions.filter((x) => x.agent === e.agent && t(x.started_at) >= start - 5 && t(x.started_at) <= end + 5)) {
        const xs = t(x.started_at);
        rows.push({ key: `t${x.seq}`, label: x.tool, sub: true, start: xs, end: x.finished_at ? t(x.finished_at) : xs + x.duration_ms,
                    status: x.status, detail: `${x.status}${x.attempt > 1 ? `, attempt ${x.attempt}` : ""}, ${ms(x.duration_ms)}` });
      }
    }
  }
  const t0 = Math.min(...rows.map((r) => r.start));
  const span = Math.max(1, Math.max(...rows.map((r) => r.end)) - t0);
  return (
    <figure className="grid gap-2">
      <div className="grid gap-px text-xs" role="img" aria-label={`Timeline of ${rows.length} steps over ${ms(span)}. The table below lists the same steps.`}>
        {rows.map((r) => {
          const left = ((r.start - t0) / span) * 100;
          const width = Math.max(0.6, ((r.end - r.start) / span) * 100);
          const bad = !["ok", "skipped", "running", "waiting"].includes(r.status);
          return (
            <div key={r.key} className="grid grid-cols-[11rem_1fr] items-center gap-2" title={`${r.label}: ${r.detail}`}>
              <span className={cn("truncate", r.sub ? "pl-3 font-mono text-muted" : "font-medium")}>{r.label}</span>
              <span className="relative h-3.5 rounded-sm bg-surface">
                <span
                  className={cn("absolute top-0.5 h-2.5 rounded-sm", bad ? "bg-danger" : r.sub ? "bg-trace/50" : "bg-trace", r.status === "running" && "animate-pulse")}
                  style={{ left: `${left}%`, width: `${Math.min(width, 100 - left)}%` }}
                />
              </span>
            </div>
          );
        })}
      </div>
      <figcaption className="text-xs text-muted">0 to {ms(span)}. Overlapping bars ran at the same time. Red: error, timeout or refusal.</figcaption>
    </figure>
  );
}

export function TraceTable({ events, tools }: { events: AgentRunEvent[]; tools: AgentToolExecution[] }) {
  const rows = [
    ...events.map((e) => ({ k: `e${e.seq}`, at: e.started_at, who: STEP_LABEL[e.agent] ?? e.agent, what: e.name.replace(/_/g, " "), tool: false,
                            status: e.status, err: e.error_type, attempt: e.attempt, dur: e.finished_at ? e.duration_ms : null, tok: e.input_tokens + e.output_tokens, args: null as string | null })),
    ...tools.map((x) => ({ k: `t${x.seq}`, at: x.started_at, who: STEP_LABEL[x.agent] ?? x.agent, what: x.tool, tool: true, status: x.status, err: x.error_type,
                           attempt: x.attempt, dur: x.duration_ms, tok: x.input_tokens + x.output_tokens,
                           args: Object.entries(x.arguments).map(([k, v]) => `${k}: ${v}`).join(", ") || null })),
  ].sort((a, b) => a.at.localeCompare(b.at));
  return (
    <div className="max-h-[28rem] overflow-auto">
      <table className="w-full text-left text-sm tabular-nums">
        <thead className="sticky top-0 bg-bg text-muted">
          <tr className="border-b border-line">
            {["Time", "Agent", "Step or tool", "Result", "Duration", "Tokens"].map((h, i) => (
              <th key={h} scope="col" className={cn("py-2 pr-3 font-medium", i >= 4 && "text-right")}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((r) => (
            <tr key={r.k}>
              <td className="py-1.5 pr-3 text-muted">{new Date(r.at).toLocaleTimeString([], { hour12: false })}</td>
              <td className="py-1.5 pr-3">{r.who}</td>
              <td className="py-1.5 pr-3">
                {r.tool ? <code className="text-xs">{r.what}</code> : r.what}
                {r.attempt > 1 && <span className="ml-1 text-xs text-muted">attempt {r.attempt}</span>}
                {r.args && <span className="block text-xs text-muted">{r.args}</span>}
              </td>
              <td className="py-1.5 pr-3">
                <span className={cn(["ok", "skipped", "running", "waiting"].includes(r.status) ? "text-fg" : "font-medium text-danger")}>
                  {r.status}{r.err ? ` (${r.err})` : ""}
                </span>
              </td>
              <td className="py-1.5 pr-3 text-right">{ms(r.dur)}</td>
              <td className="py-1.5 text-right">{r.tok || ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function TracePanel({ trace, description }: { trace: AgentTrace; description?: string }) {
  return (
    <Panel
      title="Execution trace"
      description={description ?? `${trace.events.length} events and ${trace.tool_executions.length} tool calls. Tool arguments are recorded as names and kinds only.`}
    >
      <TraceTimeline trace={trace} />
      <div className="mt-5"><TraceTable events={trace.events} tools={trace.tool_executions} /></div>
    </Panel>
  );
}
