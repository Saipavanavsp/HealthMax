# LangGraph workflows

Defined in `backend/app/agents/graph.py`; the live diagram is `GET /api/v1/agents/graph` (Mermaid).

```mermaid
graph TD
  start([start]) --> authorize
  authorize -.->|denied| finalize
  authorize -.->|granted| classify_intent --> plan
  plan -.->|fan-out, one parallel step| monitoring & ml & document & research
  plan -.->|no data agent needed| aggregate
  plan -.->|action not authorised| finalize
  monitoring & ml & document & research --> aggregate
  aggregate --> report --> safety
  safety -.->|retry: regenerate the overview once| report
  safety -.->|rejected| finalize
  safety -.->|passed| prepare_action
  prepare_action -.->|approval needed| human_approval
  prepare_action -.->|no action| finalize
  human_approval -->|interrupt until the bound approver decides| finalize
  finalize --> done([end])
```

| Node | Does |
| --- | --- |
| `authorize` | Re-checks the requester (active, not an administrator on patient data, read access to the patient), records the patient's consent, decides whether an LLM may be used (configured, consent, external-provider approval), loads consented memory, detects urgent-risk language. |
| `classify_intent` | Rules (optionally an LLM fallback): intent, data domains, period, report type, models. |
| `plan` | Selects only the agents the intent needs (patient agents are dropped without a patient), proposes an action (record, share, notify) and authorises it before any work is done. |
| data agents | `monitoring`, `ml`, `document`, `research` run in one parallel step (bounded by `AGENT_MAX_PARALLEL_AGENTS`). Each writes only its own result key. |
| `aggregate` | Deferred node (`defer=True`): runs once after every branch finished. |
| `report` | Report Generation agent. |
| `safety` | Safety and Validation agent: `passed`, `passed_with_changes`, `retry` or `rejected`. |
| `prepare_action` | Stores a report as a draft (with its content hash) and opens the bound approval. |
| `human_approval` | `interrupt()`; on resume re-reads and validates the decision. |
| `finalize` | Re-authorises, verifies the content hash, runs the approved action (record or share), saves consented memory, releases the result. |

Only the agents a request needs run, and only the report agent (overview) and the safety agent (second review)
call the LLM, each at most once per pass. Urgent and out-of-scope requests run no data agent at all.

## State

`AgentState` (`app/agents/state.py`) is a `TypedDict` so checkpoints stay plain JSON. Fields:

| Group | Fields |
| --- | --- |
| Request | `run_id`, `conversation_id`, `authenticated_user_id`, `patient_id`, `request`, `task`, `options`, `created_at`, `updated_at` |
| Authorization | `authorization_status`, `authorization_reason`, `consent_status`, `llm_allowed`, `llm_note`, `urgent_notice` |
| Planning | `intent`, `selected_agents`, `plan`, `execution_status`, `memory` |
| Results | `research_results`, `document_results`, `monitoring_results`, `ml_results`, `aggregated`, `report_content`, `safety_results`, `citation_references` |
| Control | `warnings`, `errors` (append reducers), `retry_count`, `proposed_action`, `human_approval_status`, `approval`, `final`, `outcome` |

Every node update is validated by `validate_update` against a strict Pydantic model (`StateUpdate`, unknown keys
rejected; agent results must have a known status; intents and verdicts are enumerations). Updates that would put
raw documents, page text, signal samples, names, e-mail addresses or credentials into the state are rejected
(`InvalidStateUpdate`): the workflow fails closed. Database sessions and users travel in the run config and are
never checkpointed.

## Intent classification

`app/agents/intent.py` matches keyword patterns per domain (monitoring, document, research, ML: anomaly, fall,
activity), share and report phrases, treatment-decision questions and periods ("last 14 days", "weekly"):

| Signal | Intent |
| --- | --- |
| share/send/forward + report/summary, or + a care-team role | `share_report` |
| asks for a treatment decision ("should I stop taking ...") | `document_question` (quotes only, plus a notice) |
| report/summary/overview words | `report` (type from the models and period mentioned) |
| one domain | that domain's intent |
| several domains | `combined` |
| nothing recognised | `out_of_scope` |

`AGENT_INTENT_LLM_FALLBACK=true` asks the LLM only when the rules find nothing; off by default.

## Retries, timeouts and partial failure

| Mechanism | Default |
| --- | --- |
| Tool attempt timeout (LLM tools: plus `LLM_TIMEOUT_SECONDS`) | `AGENT_TOOL_TIMEOUT_SECONDS=60` |
| Retries with exponential back-off, transient errors only | `AGENT_TOOL_MAX_ATTEMPTS=3`, `AGENT_RETRY_BACKOFF_SECONDS=0.5` |
| Circuit breaker per tool (opens after consecutive transient failures, half-open after the cooldown) | `AGENT_CIRCUIT_FAILURES=5`, `AGENT_CIRCUIT_COOLDOWN_SECONDS=30` |
| Per-agent time limit (all its tool calls) | `AGENT_TIMEOUT_SECONDS=180` |
| Whole-workflow deadline | `AGENT_RUN_TIMEOUT_SECONDS=300` |
| Node retries for database hiccups | LangGraph `RetryPolicy`, 2 attempts (not on the safety node) |
| Safety-driven regeneration of the AI overview | `AGENT_REPORT_RETRIES=1` |
| Partial failure: a failed agent becomes an "unavailable" section; the report lists what is missing | always |
| Cancellation, checked before each agent and tool attempt | `POST /runs/{id}/cancel` |
| Idempotency: the same `Idempotency-Key` (header or body) returns the same run; a different request with the same key is refused (409) | per requester |

## Checkpoints and recovery

With PostgreSQL, `PostgresSaver` writes a checkpoint after every step (tables `checkpoints`,
`checkpoint_writes`, `checkpoint_blobs`, `checkpoint_migrations`, created by the saver and ignored by Alembic's
drift check). A paused workflow survives restarts; a crashed or stalled one is resumed with
`POST /runs/{id}/resume` without repeating finished steps. Checkpoints contain workflow state, so they are deleted
when a run finishes; a crashed run keeps its checkpoint for 24 hours. With SQLite (tests) an in-memory saver is
used.

## Run statuses

`queued`, `running`, `awaiting_approval`, `completed`, `rejected` (approver declined), `blocked` (safety agent
rejected), `expired` (approval expired), `failed` (`not_authorized`, `access_revoked`, `safety_failed`,
`invalid_state`, `workflow_error`), `cancelled`.
