# API reference

The live, authoritative reference is the OpenAPI document served by the backend:

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`
- Raw schema: `http://localhost:8000/openapi.json`

All endpoints are under `/api/v1`. Authenticated endpoints need `Authorization: Bearer <access_token>`.
In Swagger, click **Authorize** and paste the `access_token` returned by `/auth/login`.

## Conventions

- **Errors** always use this shape:
  ```json
  {"error": {"code": "conflict", "message": "An account with this email already exists.",
             "request_id": "6f1c…", "details": null}}
  ```
  Codes: `validation_error` (422), `unauthenticated` (401), `invalid_password` (400), `forbidden` (403),
  `not_found` (404), `conflict` (409), `account_locked` (423), `rate_limited` (429, with `Retry-After`),
  `internal_error` (500).
- **Pagination**: `?page=1&page_size=20` (max 100). Responses are `{items, total, page, page_size}`.
- **Request IDs**: send `X-Request-ID` to correlate. It is echoed in the response header and in error bodies.

## Endpoints (Phase 1)

### System
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| GET | `/healthz` | – | Liveness |
| GET | `/readyz` | – | Readiness (database, Redis). `503` if degraded |

### Auth (`/api/v1/auth`)
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| POST | `/register` | – | Create a `patient`, `caregiver` or `healthcare_professional` account. Rate limited. |
| POST | `/login` | – | Returns `{access_token, expires_in, user}` and sets the `hm_refresh` HttpOnly cookie. Locks for 15 min after 5 failures. Rate limited. |
| POST | `/refresh` | cookie | Rotates the refresh cookie and returns a new access token. Replaying an old token revokes the session. |
| POST | `/logout` | cookie | Revokes the current session and clears the cookie. |
| POST | `/verify-email/request`, `/verify-email/confirm`, `/password-reset/request`, `/password-reset/confirm` | – | P7-10 links; see [email-verification-and-password-reset.md](email-verification-and-password-reset.md). |
| POST | `/email-change/request` | bearer | Body `{"new_email", "current_password"}`. 202 with the same text whether or not the address is in use; the link goes to the new address. 400 `invalid_password`, 409 same address. |
| POST | `/email-change/confirm` | – | Body `{"token"}`. Changes and verifies the address, revokes every session, notifies the old address. 400 `invalid_or_expired_link`. |
| GET | `/sessions` | bearer | Active sessions (devices) for the current user. |
| DELETE | `/sessions/{session_id}` | bearer | Sign out a specific session. |

### Users
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| GET | `/users/me` | bearer | Current user with role profile. |
| PATCH | `/users/me` | bearer | Update name, patient profile (DOB, sex at birth, height, timezone, consents) or professional profile. |
| POST | `/users/me/password` | bearer | Change password. Signs out all *other* sessions. |
| GET | `/users/me/export` | bearer | JSON download of all personal data held. |
| DELETE | `/users/me` | bearer | Body `{"password": "...", "confirm": "DELETE"}`. Erases PII and disables the account. |
| GET | `/users/me/care-team` | bearer | Patient: who has access. Member: whose data they can see. |
| POST | `/users/me/care-team` | patient | Body `{"email", "relationship_type": "caregiver" \| "healthcare_professional"}`. |
| DELETE | `/users/me/care-team/{id}` | patient or member | Revoke a relationship. |
| GET | `/patients/{patient_id}` | bearer | Basic patient record, subject to the access policy (audited). |

| GET | `/patients` | bearer | Patients the caller may view: themselves (patients) or patients who granted access. |

### Health monitoring (`/api/v1/health`)
`patient_id` (query) is optional for patients and required for caregivers and professionals. See
[health-data.md](health-data.md) for metrics, units and formats.

| Method | Path | Who | Description |
| --- | --- | --- | --- |
| GET | `/metrics` | any | Metric catalogue: units, accepted units, plausible range, default thresholds. |
| GET | `/measurements?metric_type=&source=&start=&end=&page=` | read | Paginated readings, newest first, each with `source` and `source_label`. |
| POST | `/measurements` | write | One reading: `{metric_type, value, unit?, measured_at (with offset), source: manual\|device, notes?}`. `409` on a duplicate. |
| POST | `/measurements/batch` | write | Device ingestion, up to 1000 readings. Idempotent. Returns `{created, duplicates, rejected, errors}`. |
| DELETE | `/measurements/{id}` | write | Patients: any of their own readings. Professionals: only readings they recorded. |
| POST | `/measurements/import` | write | Multipart CSV (`file`, `source`). Returns an import report with per-row errors. |
| GET | `/measurements/import/template` | any | Example CSV. |
| GET | `/imports` | read | Last 20 import reports. |
| GET | `/trends?metric_type=&days=1..365` | read | Daily aggregates in the patient's time zone, summary, previous-period change, threshold counts, source counts. |
| GET | `/overview` | read | Latest reading, 7-day mean and 7-day sparkline for every metric. |
| GET | `/thresholds` | read | Effective highlight thresholds per metric (`is_default` flag). |
| PUT | `/thresholds` | write | `{metric_type, low, high}`. |
| DELETE | `/thresholds/{metric_type}` | write | Revert to the defaults. |
| POST | `/simulate` | patient | `{days, seed?}`. Replaces this patient's simulated data. Reports the injected-episode dates. |
| DELETE | `/simulate` | patient | Remove simulated readings only. |

"read" means the patient, caregivers and professionals with an active relationship, and admins. "write"
means the patient and professionals with an active relationship.

### Machine learning
Learned models need the patient's **AI analysis consent** (`consent_ai_processing`). Without it, activity
recognition returns `403`, fall detection runs on the rules only, and anomaly analysis runs only the robust
z-score. A missing model returns `503 model_unavailable`. Inference endpoints are rate limited to 30 requests
per minute. Signal inputs take `recorded_at` (with a UTC offset), `sample_rate_hz` (10–500), `acc_unit`
(`g` or `m/s2`), `acc` `[[x,y,z],…]`, optional `gyro` (rad/s), and `source` (`device`, `simulated` or
`public_dataset`). The maximum is 60,000 samples. Inference that takes longer than
`ML_INFERENCE_TIMEOUT_SECONDS` (default 20) returns `504 inference_timeout`. Every result names the model,
version and variant that produced it.

The documented paths are under `/ml/`: `POST /ml/activity/predict`, `POST /ml/fall/predict`,
`POST /ml/anomaly/analyze` and `GET /ml/anomaly/history`. They are the same handlers as the older paths in the
table, which keep working.

| Method | Path | Who | Description |
| --- | --- | --- | --- |
| POST | `/activity/predict` | write + consent | Per-window activity (`start_s`, `end_s`, absolute `start_time`, `end_time`), confidence and probabilities, plus a summary. `model`: `primary`, `feature_model`, `cnn` or `cnn_lstm`. `store` (default true) saves the result. |
| GET | `/activity/history`, `/activity/history/{id}` | read | Stored analyses (the detail view includes windows). |
| GET | `/activity/samples`, `/activity/samples/{id}` | any | Demo recordings from UCI HAR **test** participants (public data, not patient data). |
| POST | `/fall-detection/predict` | write | Candidates with rule criteria, phases, classifier probability and confidence. Fall-like candidates at or above the sensitivity create events, and the candidate's `verification_status` is `pending_review`; otherwise it is `not_recorded`. |
| GET | `/fall-detection/events?status=` | read | Event history. |
| POST | `/fall-detection/events/{id}/review` | patient, caregiver, professional | `{status: confirmed\|false_alarm, note?}`. `409` if already reviewed. |
| GET / PUT | `/fall-detection/settings` | read / write | `{enabled, sensitivity (0.05–0.95)}`. |
| GET | `/fall-detection/samples`, `/fall-detection/samples/{id}` | any | Demo motion windows (labelled `synthetic`). |
| POST | `/anomaly/analyze` | read | `{analysis_days 3–30, baseline_days 14–120, methods?, include_today?}`. Returns per-day flags, confidence, severity and plain-language deviations, plus methods run or skipped with reasons. |
| GET | `/anomaly/history`, `/anomaly/runs/{id}` | read | Earlier analyses. |
| GET | `/ml/models` | any | Installed model versions with metrics, training data and limitations. |
| GET | `/ml/models/{model_id}?version=` | any | One model card (`har`, `fall`, `anomaly`): available versions, per-model metrics, per-class results, confusion matrices, dataset version, split and limitations. `404` for unknown ids or versions. |
| GET | `/ml/evaluations` | any | Model comparisons on held-out participants (baseline vs. served), fall stream results (events detected, false alarms per hour) and the anomaly planted-episode report. |

### Agents (multi-agent workflows)
Workflows run in the background: `POST /agents/run` returns `202` with a run in `queued`; poll
`GET /agents/runs/{id}/status` (or `/runs/{id}`) until the status is final or `awaiting_approval`. Behaviour is in
[agentic-architecture.md](agentic-architecture.md), [langgraph-workflows.md](langgraph-workflows.md) and
[human-approval.md](human-approval.md).

| Method | Path | Who | Description |
| --- | --- | --- | --- |
| POST | `/agents/run` | read access to the patient (patients default to themselves; admins: no patient only) | `{request, task?: auto\|monitoring\|document\|research\|ml_analysis\|report\|share_report\|combined (v1: health_summary\|question\|ml_check), patient_id?, conversation_id?, idempotency_key?, options?: {days, report_type, record_to_patient_record, notify, report_id, recipient_id, fall_recording_id, activity_recording_id}}`. Header `Idempotency-Key` also accepted: a repeat returns the same run, a different request with the same key `409`. `429` beyond 3 active workflows per user or 10 starts per minute. |
| GET | `/agents/runs?patient_id=&status=&conversation_id=` | requester, patient, professionals with write access | Summaries. |
| GET | `/agents/runs/{id}` | same, plus the approver | Status, intent, selected agents, result (a draft while `awaiting_approval`), safety verdict, approval, and `can_approve`, `can_cancel`, `can_resume`, `stalled` for the caller. |
| GET | `/agents/runs/{id}/status` | same | Real per-step states from the trace. |
| GET | `/agents/runs/{id}/trace` | same | Events and tool executions (argument names and kinds only). |
| POST | `/agents/runs/{id}/approve` | the bound approver only | `{data_hash, note?}`: the SHA-256 of the content reviewed. `403` other users, `409` changed content, expired or already decided. |
| POST | `/agents/runs/{id}/reject` | the bound approver only | `{note?}` |
| POST | `/agents/runs/{id}/approval` | (deprecated) | `{decision, note?, data_hash?}` |
| POST | `/agents/runs/{id}/cancel` | requester or patient | `409` if finished. |
| POST | `/agents/runs/{id}/resume` | requester | Continue a crashed (within 24 h) or stalled run from its last checkpoint. |
| GET | `/agents/approvals/pending` | any | Approvals bound to the caller. |
| GET | `/agents/available` | any | The six agents, their tools and availability; LLM and limits. |
| GET | `/agents/metrics?days=` | any | Measured metrics of the caller's own workflows (admins: all, operational only). |
| GET | `/agents/conversations` | any | The caller's conversations. |
| GET | `/agents/reports?patient_id=`, `/agents/reports/{id}` | report visibility rules | Reports (draft, recorded, shared) with shares. |
| GET | `/agents/reports/{id}/export?format=markdown\|json` | same | Download for the caller. |
| DELETE | `/agents/reports/{id}/shares/{share_id}` | the patient | Withdraw a share. |
| GET / DELETE | `/agents/memory?patient_id=` | requester | Consent-gated snapshots kept between summaries. |
| GET | `/agents/graph` | any | Mermaid diagram of the workflow. |
| GET | `/admin/agents/metrics?days=`, `/admin/agents/runs`, `/admin/agents/runs/{id}/trace` | admin | Operational metrics and traces only; no patient identifiers or content. |
| POST | `/admin/agents/retention` | admin | Expire overdue approvals; delete finished runs older than `AGENT_RETENTION_DAYS`. |

`options.document_ids` (up to 20) on `POST /agents/run` answers only from those documents (and only those the
caller may open).

### Notifications, care centre, live stream
Behaviour in [notifications.md](notifications.md) and [realtime.md](realtime.md).

| Method | Path | Who | Description |
| --- | --- | --- | --- |
| GET | `/notifications?unread_only=&patient_id=&page=` | any | Your notifications (hidden when you lost access to the patient), with `unread` count |
| GET | `/notifications/unread-count` | any | |
| POST | `/notifications/{id}/read`, `/notifications/{id}/unread`, `/notifications/read-all` | owner | |
| GET / PUT | `/notifications/preferences` | any | `{disabled_kinds, live_updates}`; `channels` is always `["in_app"]` |
| GET | `/care/overview` | any | One row per patient sharing data with you (patients: themselves): what may need attention. Audited per patient. |
| GET | `/stream?max_seconds=` | any | Server-Sent Events: `ready`, `notification`, `notification_read`, `measurements`, `agent_step`, `agent_run`, `care_team`, `bye`. Bearer header required. `429` beyond 5 open streams. |

### Documents and RAG
Full behaviour in [rag-architecture.md](rag-architecture.md) and [document-processing.md](document-processing.md).
Document `status`: `pending` | `processing` | `completed` | `failed` | `deleting` | `deleted`. Relevance scores in
responses rank passages; they are not probabilities of correctness.

| Method | Path | Who | Description |
| --- | --- | --- | --- |
| POST | `/documents/upload` | private: patient or professional with access (patient AI consent); library: admin or verified professional | Multipart: `file` (PDF), `title`, `category` (`research_paper` \| `guideline` \| `public_health` \| `medical_report` \| `educational`), `visibility` (`private` \| `library`), `source_note?`, `patient_id?`. `201` with `status: pending`; `409` (with the existing `document_id`) for a duplicate; `400` for invalid, encrypted or damaged PDFs. |
| GET | `/documents?scope=all\|library\|patient&patient_id=&status=&q=` | read | Documents you may see (paginated); `needs_reindex` per document |
| GET | `/documents/{id}` | read | Metadata: checksum, page/chunk/table counts, OCR pages, flagged passages, extraction status, embedding model and dimension, timestamps |
| GET | `/documents/{id}/status` | read | Job: `job` (`queued` \| `running` \| `completed` \| `failed` \| `deleting` \| `deleted`), `stage`, `pages_processed`, `attempts`, `error`, `error_code`, `needs_reindex` |
| GET | `/documents/{id}/pages/{n}?highlight={source_id}` | read | Page text and provenance (`method` text/ocr, `ocr_confidence`, headings), its passages with character offsets, and normalised boxes locating `highlight` on the page image |
| GET | `/documents/{id}/pages/{n}/image?scale=` | read | The page as PNG for the viewer (`private, no-store`) |
| POST | `/documents/{id}/reindex` | owner / uploader / admin (library) | `202`: re-extract, re-chunk and re-embed with the current model; `409` while processing |
| DELETE | `/documents/{id}` | owner / uploader / admin (library) | Removes the file, pages, passages and vectors; returns the `deleted` tombstone |
| GET | `/documents/{id}/download` | read | `{url, expires_in_seconds}`: a 5-minute SigV4 URL (S3) or the authenticated file endpoint (local) |
| GET | `/documents/{id}/file` | read | PDF stream (local storage) |
| POST | `/rag/query` | any (private documents need the patient's consent) | `{question, scope, patient_id?, document_ids?, task?: answer\|summary\|compare, conversation_id?, model?}`. Returns `mode` (`generated` \| `extractive` \| `insufficient_evidence`), `message` (the fixed sentence when evidence is insufficient), `coverage`, `facts[{text, citations}]`, `explanation` (AI interpretation), `sources[{id, source_id, document_title, page, page_verified, section_heading, extraction_method, injection_suspected, relevance, quote, text, viewer_url}]`, `unsupported_removed`, `urgent_notice`, `conversation_id`, model, embedding model, `retrieval_method`, `stale_documents`, token usage, latency. `400` for a model that is not configured. |
| POST | `/rag/search` | any | `{query, scope?, patient_id?, document_ids?, mode?: semantic\|keyword\|hybrid, rerank?, k?}`. Passages with per-stage ranks and scores, `relevant` (passes the answer threshold), `viewer_url`. No answer is generated. |
| GET | `/rag/sources/{source_id}` | read access to its document | The passage, its page text and character offsets, section, extraction method, page verification |
| GET | `/rag/options` | any | Answer models a user may choose, retrieval mode, re-ranking, embedding model, upload limit, OCR |
| GET | `/rag/history?conversation_id=`, `/rag/history/{id}` | own | Your previous questions and answers (one conversation in order) |

### Dashboard
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| GET | `/dashboard/summary` | bearer | Profile completion, sessions, care team, recent security events. |

### Admin (role `admin`)
| Method | Path | Description |
| --- | --- | --- |
| GET | `/admin/stats` | Users by role, active sessions, pending verifications, audit volume. |
| GET | `/admin/users?role=&q=&page=` | Paginated user search. |
| PATCH | `/admin/users/{id}` | `{"is_active": bool}` and/or `{"verification_status": "verified" \| "rejected" \| ...}`. Deactivation revokes sessions. |
| GET | `/admin/audit-logs?action=&actor_id=&page=` | Paginated audit trail (`action` is a prefix filter, e.g. `auth.`). |

## Example (curl)

```bash
curl -s -X POST localhost:8000/api/v1/auth/register -H 'Content-Type: application/json' \
  -d '{"email":"pat@example.org","password":"Correct-Horse-42","full_name":"Pat","role":"patient"}'

TOKEN=$(curl -s -c cookies.txt -X POST localhost:8000/api/v1/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"pat@example.org","password":"Correct-Horse-42"}' | python -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')

curl -s localhost:8000/api/v1/users/me -H "Authorization: Bearer $TOKEN"
curl -s -b cookies.txt -c cookies.txt -X POST localhost:8000/api/v1/auth/refresh
```

When calling the API directly over plain `http://localhost`, set `COOKIE_SECURE=false` in `.env` (the default
in `.env.example`) or the browser and curl will not send the refresh cookie back.
