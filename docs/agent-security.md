# Agent security and privacy

The agents add no new way to reach data: every tool calls the existing services as the requesting user, so the
care-relationship policy in `access_control.py`, consent rules and audit logging apply unchanged. On top of that:

## Authorization layers

| Layer | Enforced by | Effect |
| --- | --- | --- |
| API | `agent_service` | Start: read access to the patient (patients default to themselves); administrators cannot run agents on patient data. View: requester, patient, professionals with write access, the approver. |
| Workflow | `authorize` and `plan` nodes (`authz.py`) | Re-checked at start; actions authorised before any work; re-checked in `finalize` before an approved action runs. |
| Agent | `ToolExecutor` | Each agent may call only its listed tools; refusals are security events and never retried. |
| Patient binding | `CallContext` | Tools take no patient argument; the workflow's patient is fixed. A smuggled `patient_id` is refused. |
| Service | Phase 2-4 services | Care relationships, consent, document visibility. |
| Output | Safety agent | Every patient id seen in tool outputs must be the workflow's patient; otherwise the whole result is rejected (`blocked`). |

No tool writes patient records, permissions or thresholds. The only writes a workflow makes are its own trace, a
draft report, the approval request, and (after a valid approval) recording or sharing that report.

## Safety rules

The Safety and Validation agent (`nodes/safety_agent.py`, rules in `safety.py`) runs on every result:

- **Rejects the workflow** (nothing delivered) for: missing required report fields, data from another patient,
  a fall-like event described as a confirmed fall in model or monitoring text, an unresolved document reference,
  or a shared report that never passed safety.
- **Removes** generated sentences that diagnose, recommend starting/stopping/changing medication or treatment,
  give a dose, claim certainty or safety ("looks fine", "nothing to worry about"), use numbers not in the verified
  facts, or call a fall-like event a fall. Template text that breaks a rule is removed and counted.
- **Citations**: document facts must cite listed sources whose page was verified; unverified pages are dropped.
- **Discloses** missing data, conflicting evidence, suspected prompt injection in documents, simulated data and
  model estimates; a treatment-decision question gets a notice to ask the prescribing clinician.
- **Regenerates** the AI overview once if sentences were removed (`AGENT_REPORT_RETRIES`).
- **Optional LLM review** (`AGENT_SAFETY_LLM_CHECK=true`) can only remove more; if it fails or is inconclusive the
  AI overview is left out.
- **Fails closed**: if the safety agent itself errors, the run fails with `safety_failed` and nothing is
  delivered. Its verdict is never overridden; the node has no retry policy.

These are lexical rules; see the measured recall and false-positive rate in [agent-evaluation.md](agent-evaluation.md).

## LLM use

An LLM is used only when one is configured, the patient consents to AI analysis, and, for external providers
(Anthropic, OpenAI), `LLM_EXTERNAL_PROCESSING_APPROVED=true`. The default is local Ollama. The LLM receives the
verified fact sentences (overview) or the overview sentences (review), never raw documents, signals or identity
fields.

## Data minimisation

- **Workflow state** (checkpointed) holds summaries, references and short quotes; `validate_update` rejects page
  text, full passages in sources, signal samples, names, e-mail addresses, passwords and tokens.
- **Checkpoints** are deleted when a run finishes (a crashed run's after 24 hours).
- **Traces** hold names, statuses, timings, attempts, token counts and coded reasons; tool arguments as names and
  kinds only; a scrubber drops anything that is not a short scalar.
- **Logs** never include requests, prompts, document text, health values, passwords or tokens.
- **Public APIs** do not expose prompts or internal state: the run returns the released (or draft) result, the
  safety verdict and the approval; administrators get operational data only.
- **Memory** is kept only with `consent_ai_memory` and deleted when consent is withdrawn.
- **Retention**: finished runs and traces are deleted after `AGENT_RETENTION_DAYS=180`
  (`POST /api/v1/admin/agents/retention` or at startup). Account erasure deletes runs, traces, approvals,
  reports, shares and memory; the data export includes runs and reports.

## Tracing services

OpenTelemetry stays local (`OTEL_EXPORTER=none` by default; `otlp` only to a collector you run). LangChain /
LangSmith tracing would send prompts and documents to an external service, so `LANGCHAIN_TRACING_V2`,
`LANGCHAIN_TRACING` and `LANGSMITH_TRACING` are forced to `false` at startup unless
`LANGSMITH_TRACING_APPROVED=true`.

## Tests

`test_agent_safety.py` and `test_agents_api.py` cover: tool permission refusals, smuggled patient ids, cross-patient
data blocking the workflow, safety failure failing closed, bound approvals (wrong user, wrong hash, expiry),
sharing only to care-team members with the patient's approval, external notifications refused, external LLM
blocked without approval, LangSmith guard, telemetry without patient data, administrators without content, and
account erasure.
