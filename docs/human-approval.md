# Human approval

Actions that record or disclose health information need a named person's approval. The workflow pauses with
LangGraph `interrupt()`; the checkpoint survives restarts (PostgreSQL).

| Action | Approver | When proposed |
| --- | --- | --- |
| `record_report`: add a report to the patient's record (the care team can then see it) | the requester if they are the patient or a healthcare professional with write access; otherwise (for example a caregiver) the patient | `task=report`, or `options.record_to_patient_record=true` |
| `share_report`: share a report with one care-team member | **always the patient** | `task=share_report` with `report_id` and `recipient_id` |
| `export_report` to another party | always the patient | reserved |
| `external_notification` | none: refused (no channel is configured) | `options.notify=true` |

Before anything is proposed the action is authorised: the report must belong to the patient and not be blocked;
the proposer must be the patient, the report's author or a professional with write access; the recipient must be
an active care-team member other than the patient.

## Binding

Each approval row (`agent_approvals`) is bound to:

- `approver_user_id`: the only user whose decision counts;
- `patient_id`, `action`, `recipient_user_id`;
- `report_id` and `data_hash`: SHA-256 of the report's exact content;
- `run_id` (one approval per workflow) and `expires_at` (`AGENT_APPROVAL_TTL_HOURS=72`).

`POST /agents/runs/{id}/approve` requires the `data_hash` of the content the approver reviewed (the UI sends the
hash shown with the draft). The decision is refused when:

- the user is not the bound approver, or no longer has access to the patient (403, audited as `agent.approval_denied`);
- the hash differs from the bound one (409: review again);
- the approval is no longer pending or has expired (409).

`POST /agents/runs/{id}/reject` needs no hash. Decisions are audited (`agent.approval`).

## Resume and execution

The decision only wakes the workflow (`Command(resume={"approval_id": ...})`). The `human_approval` node then
re-reads the approval **from the database** and accepts it only if it is `approved`, decided by the bound approver,
for the bound hash and report, and decided before expiry. An approval from another user or another workflow can
never be valid: the row is per run and the approver is fixed.

`finalize` then re-authorises the requester and the action, recomputes the report's content hash and compares it
with the approved hash, and only then records the report (`status=recorded`) or creates the share, audited as
`agent.record_report` / `agent.share_report`. Any mismatch ends the workflow without acting.

## Expiry

Nothing is ever approved because of a timeout. Overdue approvals are closed lazily (whenever runs or approvals are
read, and at startup): the approval becomes `expired`, the run `expired`, its checkpoint is deleted and an
`expired` event is traced. The draft report stays private to its author and the patient.

## Who sees a draft

While a workflow waits, its draft result is visible to the requester, the patient, professionals with write
access, and the approver. Caregivers see someone else's draft only after it is recorded or shared with them.

## Interfaces

- **Human Approval Center** (`/agents/approvals`): requests bound to the signed-in user, with the draft and its
  fingerprint, approve/reject with an optional note.
- `GET /api/v1/agents/approvals/pending`: the same list for API clients.
- The run page and the AI assistant show the approval panel inline for the approver.
