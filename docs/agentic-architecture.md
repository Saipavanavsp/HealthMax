# Agentic architecture (Phase 5)

HealthMax AI answers free-text requests ("Generate my weekly report", "What does my discharge letter say about
follow-up?") with a LangGraph workflow of six specialised agents. The workflow is deterministic where it can be,
traced end to end, checked by a safety agent before anything is released, and paused for a named person before
anything is recorded or shared. No agent diagnoses, prescribes, changes treatment, changes records, permissions or
thresholds, confirms or dismisses a fall-like event, or contacts anyone.

Related: [langgraph-workflows.md](langgraph-workflows.md) (graph, state, routing),
[agent-tools.md](agent-tools.md), [human-approval.md](human-approval.md), [agent-security.md](agent-security.md),
[agent-observability.md](agent-observability.md), [agent-evaluation.md](agent-evaluation.md).

## Components

```
Browser ─ /assistant, /agents, /agents/runs/[id], /agents/approvals, /agents/performance, /reports, /assistant/history
   │
FastAPI  /api/v1/agents/*  ── agent_service (access rules, idempotency, approvals, reports, metrics, retention)
   │
runner ── bounded worker pool (AGENT_MAX_CONCURRENT_RUNS) ── LangGraph graph (app/agents/graph.py)
   │                                                            │ checkpoints: PostgresSaver (PostgreSQL)
   │                                                            │ nodes: app/agents/nodes/*
   │                                                            └ tools: app/agents/tools/* via ToolExecutor
   │
Phase 2-4 services, unchanged: measurement_service, anomaly/activity/fall services, rag_service, document_service
```

| Package | Responsibility |
| --- | --- |
| `app/agents/state.py` | Typed workflow state (`AgentState`) and the strict validator every node update passes through |
| `app/agents/intent.py` | Rule-based intent classification (optional LLM fallback, off by default) |
| `app/agents/planner.py` | Which agents run, in parallel, and which action (record, share) follows |
| `app/agents/authz.py` | Workflow-level authorization on top of `access_control.py`; who must approve |
| `app/agents/nodes/` | `orchestration` (authorize, classify, plan, aggregate, report node), `monitoring`, `ml`, `documents` (document + research agents), `report`, `safety_agent`, `actions` (store, approve, finalize), `common` |
| `app/agents/tools/` | Typed tools per domain, `executor.py` (permissions, timeouts, retries, circuit breaker, LLM semaphore), `circuit.py` |
| `app/agents/safety.py` | Deterministic safety rules (pure functions) |
| `app/agents/provenance.py` | Model version, training data and evaluation provenance (real and synthetic kept apart) |
| `app/agents/tracing.py`, `app/core/telemetry.py` | Execution events, tool executions, OpenTelemetry spans, LangSmith guard |
| `app/services/agent_service.py`, `report_service.py` | API-facing rules, reports, shares, retention |

## The six agents

| Agent | What it does | LLM? |
| --- | --- | --- |
| **Health Monitoring** | Per-metric summaries of authorised measurements for the period: average, range, readings outside thresholds, change against the previous period, provenance (device / entered / simulated / model estimate), days without data, metrics without readings. Reads thresholds, cannot change them. | No |
| **ML** | Runs personal-baseline anomaly analysis; reads stored fall-like events and activity results; runs activity recognition or fall-like detection only on a recording the user chose. Every output names the model version, training data and its data kind; synthetic training is labelled; real-world validation is reported as "not performed". | No |
| **Document Intelligence** | The Phase 4 answer pipeline unchanged (hybrid retrieval, grounded generation, citation and page verification, quote-only fallback, the fixed "not enough information" answer) over documents the user may open. | Phase 4 answering model |
| **Research** | Approved sources only: the curated shared library, and PubMed titles only if explicitly configured and approved. Findings are verbatim quotes with a certainty label (hedged or stated) and conflicts between documents. | No |
| **Report Generation** | Builds the structured result (sections, references, data sources, model versions, limitations, missing information, disclaimer). With consent, a short AI-written overview of the verified facts. | Overview only |
| **Safety and Validation** | Deterministic rules plus an optional stricter-only LLM review; can remove statements, request one regeneration, or reject the whole workflow. Fails closed. | Optional second review |

## Intents and report types

Intents: `monitoring_summary`, `document_question`, `research_question`, `ml_analysis`, `report`,
`share_report`, `combined`, `out_of_scope`. Report types: daily, weekly, monthly, activity, anomaly (unusual
changes), document_research, combined. An explicit `task` in the request overrides the classifier; `auto` (the
default) classifies the text. See [langgraph-workflows.md](langgraph-workflows.md#intent-classification).

## Reports

Every report contains the patient identifier, the period, the data sources and their provenance, the model
versions, document references, the generation time, limitations, missing information and the disclaimer; the
safety agent rejects a report without these fields. Reports are stored in `agent_reports` with a SHA-256 of their
exact content:

| Status | Visible to |
| --- | --- |
| `draft` | the author, the patient, professionals with write access to the patient |
| `recorded` (after the approver agreed) | also everyone with read access to the patient (the care team) |
| shared (row in `agent_report_shares`) | also the named recipient, while they stay on the care team; the patient can withdraw it |

Downloading a report (`GET /agents/reports/{id}/export`) gives it to the requester only. Recording and sharing go
through [human approval](human-approval.md).

## Resource use (RTX 5050, 8 GB)

The local LLM (Ollama, `qwen3:8b` by default), the embedding model and the ML models share one GPU.
`AGENT_MAX_CONCURRENT_LLM_CALLS=1` serialises every LLM call across all workflows (a process-wide semaphore in
the tool executor), so parallel agents never load two generations at once. Data agents run in parallel
(`AGENT_MAX_PARALLEL_AGENTS=3`, LangGraph `max_concurrency`) because they are I/O and CPU bound. Docker Compose
caps workflows at 3 (`AGENT_MAX_CONCURRENT_RUNS`) and each user at 3 active workflows; starting is rate-limited
to 10 per minute per IP.

Measured with `qwen3:8b` on this machine (10 end-to-end cases, see [agent-evaluation.md](agent-evaluation.md)):
workflows without generated text finish in tens of milliseconds; a report with an AI overview and the safety
review took up to 16.2 s (p95), the report agent 1.9 s on average.

## Limitations

- Intent classification is keyword rules. An unusual wording can be routed to fewer or different agents
  (3 of 40 draft-labelled cases were misclassified); the result always shows how the request was understood.
- Safety checks are lexical rules plus an optional LLM review. They reduce risk; they do not understand meaning.
- Agents do not choose tools freely: each agent's tool sequence is fixed in code, which keeps the workflow
  predictable but less flexible than an autonomous tool-calling agent.
- No streaming: the UI polls real step states every second while a workflow runs.
- External notifications are not implemented; requests for them are refused.
- **Outstanding: real-world validation of the fall-like event model.** It is trained and evaluated on synthetic
  signals only; agent outputs say so and every event still requires human review.
