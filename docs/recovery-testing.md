# Failure and recovery testing (Phase 7)

Run on 2026-11-15 against the local Docker Compose stack (hardware in [performance-testing.md](performance-testing.md)),
one throw-away synthetic account per run, simulated data and a fictional 60-page PDF. The drill deletes its account
at the end. These results describe this single-host, single-backend-process configuration only.

```bash
cd backend && python -m app.security.recovery_drill --out app/security/results/recovery.json   # all scenarios
python -m app.security.recovery_drill --only postgres,backend                                   # a subset
docker compose --profile test run --rm backend-test pytest app/tests/test_recovery.py         # automated tests
```

The drill (`backend/app/security/recovery_drill.py`) restarts, kills or stops one service at a time with
`docker compose` while a client polls the API every 0.5 s. It records what that client saw (status and error codes,
whether any stack trace leaked), the time until `/readyz` was healthy again, and whether work in progress finished
without duplicate side effects or an unauthorised release. Scenarios that need a different backend configuration
(LLM, models) recreate the backend with an override and restore the normal configuration afterwards.

## Results (final run, `backend/app/security/results/recovery.json`)

| Scenario | How it was simulated | What clients saw | Recovery | Verdict |
| --- | --- | --- | --- | --- |
| PostgreSQL restart | `docker compose restart db` | 1 of 9 requests: `503 service_unavailable` with `Retry-After: 5`; no stack trace | ready 3.8 s; login and data intact; next agent workflow ran normally | Pass (after fixes P7-20, P7-21) |
| Redis restart | `docker compose restart redis` with a live stream open | 6/6 requests `200`; login `200` (rate limiter fails open, P7-09) | ready 0.6 s; live stream stayed connected; 3/3 events delivered after the restart | Pass |
| Backend kill (SIGKILL) | `docker compose kill backend` while a 60-page PDF was embedding, a report workflow was `running` and a live stream was open; then `start` | stream dropped; API unreachable while down | ready 8.4 s after the kill; stream reconnected 7.4 s after the kill and received the next event; document re-queued and `completed` on attempt 2; workflow resumed from its checkpoint (attempt 2) to `awaiting_approval` | Pass (after fix P7-23) |
| Frontend restart | `docker compose restart frontend` | 9/9 requests through the web proxy `200` in the final run (an earlier run saw one connection reset, ~2.5 s); API direct 14/14 `200` | ready within the restart | Pass |
| Ollama unavailable | backend recreated with `LLM_BASE_URL` pointing at a closed port | document question `200`, `mode: extractive` (2.3 s); report `awaiting_approval` without the AI overview, with the notice "The AI-written overview is missing: compose_narrative failed (ConnectError)" | n/a | Pass |
| LLM timeout | `LLM_BASE_URL` on a non-routable address, `LLM_TIMEOUT_SECONDS=5` | document question `200`, extractive, 8.2 s; report without overview, notice names `ConnectTimeout` | n/a | Pass |
| ML models unavailable | `ML_MODEL_DIR` pointing at a missing directory | `/readyz` `503 degraded` (`models: ArtifactError …`); activity endpoints `503 model_unavailable`; health-summary workflow `completed` from stored history | n/a | Pass |
| Document storage unavailable | `docker compose stop objectstore` | upload `503 storage_unavailable` with `Retry-After: 10` after ~12 s, no row stored; search over already indexed text `200`; a download link is still issued but fetching it fails (`ConnectError`) | after `start`: upload `201`, processed to `completed` | Pass (after fix P7-22); residual below |
| Expired approval | approval's `expires_at` moved into the past, then approved | `409` "This approval request has expired. Start the workflow again if it is still needed." | run `expired`; nothing released | Pass |
| Failed report generation | covered by the two LLM scenarios (overview generation fails) and by `test_agents_api.py` (tool timeouts, crashed finalisation) | report still produced from verified data, with a notice; never with invented text | n/a | Pass |

**No duplicate actions, no unauthorised release.** For every workflow in the drill the database held exactly one
report and one approval row, and no report was recorded or shared and no approval was approved except by the
approver (`approved_or_recorded = 0` in every scenario; the drill declines its own drafts at the end).

**Live updates.** HealthMax uses Server-Sent Events, not WebSockets. When the stream drops, the web app reconnects with
back-off, refreshes the session on `401`, and polls (agent progress, care view every minute) until the stream is back
(`frontend/lib/event-stream.ts`). The drill's client reconnected 1 s after each drop and was live again 7.4 s after a
backend kill, about one second after the backend became ready.

**Health checks.** `/healthz` reports the process; `/readyz` checks the database, Redis, model artifacts and, since
this phase, a real read through the agent checkpoint store. The LLM and object storage are deliberately not part of
`/readyz`: both are optional for most features (extractive answers, indexed search), and a failing readiness check
would take the whole backend out of service. Their failures surface per request instead (`503` with a clear code).

## Findings and fixes

| ID | Severity | Finding | Status |
| --- | --- | --- | --- |
| P7-20 | Medium | After a PostgreSQL restart the agent checkpoint pool (psycopg, separate from SQLAlchemy) kept dead connections: the next workflow failed with `AdminShutdown`, while `/readyz` still said `agent_checkpoints: ok` | **Fixed**: the pool validates connections on checkout (`check=ConnectionPool.check_connection`, `app/agents/graph.py`); `/readyz` does a real checkpoint read. Verified by the drill (workflow after the restart completed) |
| P7-21 | Low | A database outage returned an opaque `500 internal_error` | **Fixed**: `OperationalError` → `503 service_unavailable` + `Retry-After` (`app/main.py`); `test_database_outage_returns_a_retryable_503_without_details` |
| P7-22 | Low | Document storage outage: upload returned `500` (one run: connection dropped) | **Fixed**: botocore connection errors → `503 storage_unavailable`; storage client fails faster (3 s connect timeout, 2 attempts); `test_storage_outage_on_upload_returns_503_and_stores_nothing`. Residual: still ~12 s before the error (Docker DNS for the stopped service); download links are signed locally and only fail when fetched |
| P7-23 | Medium | A workflow interrupted by a process restart stayed `running` until the stall timeout (run timeout + 60 s, about 6 min) and needed a manual resume; re-executing the interrupted report step would have stored a second report | **Fixed**: startup re-queues `running`/`queued` workflows, which continue from their checkpoint (`runner.recover_interrupted`, `AGENT_RECOVER_ON_STARTUP`, default on); `create_report` reuses the identical report of the same run. Tests in `test_recovery.py`; verified by the backend-kill drill |

Also fixed while running the suite: a flaky test fixture (`pdf_fixtures.make_pdf` embedded the current time, so two
"identical" PDFs differed across a second boundary and the duplicate-upload test could fail). The creation date is
now fixed.

## Limitations

* **Single process.** Startup recovery assumes one backend process per database. With several replicas, set
  `AGENT_RECOVER_ON_STARTUP=false` (a restarting replica would re-queue runs another replica is executing) and use a
  leader or a lease; the manual resume of stalled runs still works.
* Restarts were tested one at a time on one host. Not tested: host reboot, disk full, network partitions between
  containers, PostgreSQL failover, data corruption or restoring from backup (no backup procedure is defined for the
  local stack; see [deployment-readiness.md](deployment-readiness.md)).
* A kill can interrupt a document mid-embedding; it is re-processed from the start (attempt 2). The drill checked the
  final status, page count and error only, not the chunk rows (see `test_restart_recovery_requeues_interrupted_documents`).
* The LLM timeout scenario used a connect timeout. A server that accepts and then stalls mid-answer is bounded by
  `LLM_TIMEOUT_SECONDS` (120 s by default) and the agent tool timeout; that case is covered by the tool-timeout tests
  in `test_agents_api.py`, not by the live drill.
