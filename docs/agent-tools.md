# Agent tools

Tools live in `backend/app/agents/tools/` and are listed by `GET /api/v1/agents/available`. Each tool has a strict
Pydantic argument schema (unknown fields rejected), a list of agents allowed to call it, a summariser that keeps
only operational facts for the trace, and calls the **same service functions as the REST API, as the requesting
user**, so `access_control.py`, consent rules, audit logging and the ML/RAG safeguards apply unchanged.

**No tool takes a `patient_id`.** The patient is fixed for the whole workflow in the call context; an agent cannot
point a tool at another patient (a smuggled `patient_id` is refused as `unexpected_argument`). No tool writes
patient records, permissions or thresholds.

## Catalogue

| Tool | Agents | Notes |
| --- | --- | --- |
| `get_health_trends` | monitoring, ml | Per-metric summary, provenance counts, missing days, metrics without readings |
| `get_patient_measurements` | monitoring | Latest readings of one metric with their source |
| `get_anomaly_history` | monitoring, ml | Stored unusual-change analyses |
| `get_threshold_configuration` | monitoring | Read-only thresholds |
| `analyze_health_anomaly` | ml | Robust z-score always; Isolation Forest and autoencoder only with AI consent |
| `predict_activity` | ml | Only on a chosen demo recording (`options.activity_recording_id`); needs consent; not stored |
| `detect_fall_like_event` | ml | Only on a chosen demo recording; `record=False`: never creates events; never a confirmed fall |
| `get_fall_event_history` | ml | Pending-review count and recent fall-like events |
| `get_activity_history` | ml | Stored activity results |
| `get_model_metadata` | ml, report | Version, training data and data kind, evaluation (real and synthetic apart), limitations |
| `search_authorized_documents` | document, research | Phase 4 search over documents the user may open |
| `retrieve_document_passages` | document, research | Verbatim quotes (600 characters) and page verification |
| `get_document_metadata` | document, research | Title, category, status, pages, publication year |
| `get_document_page` | document | Page method, headings, passage ids (no page text) |
| `answer_from_documents` | document | Phase 4 answer pipeline; full passages removed from the output |
| `search_approved_sources` | research | Shared library (approved categories) + optional PubMed |
| `retrieve_research_document` | research | One approved library document's relevant passages |
| `summarize_research_evidence` | research | Quotes with certainty labels; conflicts between documents |
| `retrieve_report` | report, prepare_action | Report metadata and content hash (patient-bound) |
| `export_report` | report | Report body for the requester |
| `create_report` | prepare_action | Draft only, after the safety agent passed it |
| `compose_narrative` | report | LLM overview of verified facts (LLM) |
| `llm_safety_review` | safety | LLM second review that can only flag sentences (LLM) |

## Executor

`ToolExecutor.call(agent, tool, args)` (`tools/executor.py`) is the only way to reach a tool:

1. **Permission**: unknown tool or an agent outside the tool's list: refused (`unknown_tool`,
   `tool_not_permitted`), logged as a security event and traced as `denied`; never retried.
2. **Arguments**: validated strictly (`unexpected_argument` / `invalid_arguments`, traced as `denied`).
3. **Circuit breaker**: an open circuit fails fast (`circuit_open`).
4. **LLM semaphore**: tools that call the LLM wait for the process-wide semaphore (`AGENT_MAX_CONCURRENT_LLM_CALLS`).
5. **Timeout** per attempt in a bounded thread pool; **retries** with exponential back-off for transient errors
   only (timeouts, dropped connections, database hiccups, LLM back-end errors). Permission, consent, validation and
   not-found errors are never retried.
6. **Deadline and cancellation** checked before each attempt (the agent's own limit and the run's).
7. **Trace**: one `agent_tool_executions` row per attempt, with argument names and kinds only (for example
   `{"days": "number"}`), status, attempt, duration, tokens and a short summary, plus an OpenTelemetry span.

A timed-out call cannot be killed (Python threads); it finishes in the background and its result is discarded.
Each call opens its own database session.

## External research

`AGENT_EXTERNAL_RESEARCH_PROVIDER=pubmed` sends the research question to NCBI E-utilities and returns titles,
journals, dates and links only (no abstracts), labelled "external record, not verified by HealthMax". Because the
question leaves the machine it also needs `AGENT_EXTERNAL_RESEARCH_APPROVED=true`; otherwise the status is
`not_approved` and nothing is sent. Default: `none`. The user's identity and patient data are never sent.
