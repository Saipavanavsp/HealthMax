# Agent observability

Everything shown about a workflow comes from what was recorded while it ran; no progress is simulated.

## Execution records

| Table | One row per | Fields |
| --- | --- | --- |
| `agent_runs` | workflow | status, intent, selected agents, report type and period, authorization and consent status, safety outcome, approval status, retry count, tokens, LLM model, durations, error code |
| `agent_run_events` | authorization, classification, plan, agent start/finish, aggregation, approval request and decision, finalisation, status changes | agent, kind, name, status (`running` until it finishes), attempt, started/finished, duration, error type, tokens, scrubbed detail |
| `agent_tool_executions` | tool attempt | agent, tool, status (`ok`, `error`, `timeout`, `denied`, `circuit_open`), attempt, timings, error type, tokens, argument kinds, result summary |
| `agent_approvals` | approval request | binding, status, decision, wait time |
| `agent_evaluation_results` | evaluation case | suite, case, passed, expected, observed, label status |

Rows are committed immediately, so a running workflow can be watched. Details carry only operational facts.

## Interfaces

| Where | What |
| --- | --- |
| `GET /agents/runs/{id}/status` | Real state of each step (pending, running, ok, error, skipped, waiting) with durations; polled every second by the UI while a workflow runs |
| `GET /agents/runs/{id}/trace` | All events and tool executions |
| **Agent Execution Traces** (`/agents/runs/[id]`) | Timeline drawn from the recorded start and finish times (overlapping bars are agents that really ran in parallel) plus the full table |
| **Agent Workflow Dashboard** (`/agents`) | The user's workflows by status, how each request was understood, agent availability |
| **Agent Performance** (`/agents/performance`, `GET /agents/metrics`) | Own workflows: duration average and p95, per-agent and per-tool reliability (errors, retries, timeouts, refusals), tokens, safety verdicts and regenerations, approval waits |
| Administration page (`/admin/agents/*`) | The same for all workflows, operational data only (no content, no patient identifiers) |

## OpenTelemetry

`app/core/telemetry.py` creates spans `agent.run` (per execution) and `agent.tool.<name>` (per attempt) with run
id, agent, tool, status, attempt and duration attributes, never content or patient data. Exporters:

| `OTEL_EXPORTER` | Effect |
| --- | --- |
| `none` (default) | spans created, not exported |
| `console` | printed by the backend |
| `otlp` | sent to `OTEL_EXPORTER_OTLP_ENDPOINT` (a collector you run, e.g. `http://localhost:4318/v1/traces`) |
| `memory` | tests |

LangSmith is off unless `LANGSMITH_TRACING_APPROVED=true` (see [agent-security.md](agent-security.md)).

## Logs

Structured events `agent.event`, `agent.tool`, `agent.tool_denied`, `agent.cross_patient_data`,
`agent.safety_failed`, `agent.run_failed` with run id, agent, tool, status, attempt, duration and error type.

## Health

`/readyz` includes `agent_checkpoints` (the checkpoint saver can be reached).
