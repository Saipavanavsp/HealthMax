# Running several API replicas (P7-19 / P7-23)

**Status (2026-11-25): PARTIALLY DONE.** The code-owned shared-state and recovery problems found in the review below are
fixed and tested locally against a real PostgreSQL and a real Redis. **Multi-replica operation has not been run on
real infrastructure, load-tested or verified on staging**, and the items in "Still required" remain. Do not describe
HealthMax as multi-replica ready until those are done.

## Review of single-process assumptions

| Area | Before | Now | Evidence |
|---|---|---|---|
| Authentication, sessions | Stateless JWT + session row checked on every request (PostgreSQL) | Unchanged: already replica-safe | `deps.get_current_user` |
| Rate limits | Redis fixed window (shared), process-local fallback | **Sliding window, one atomic Lua script on Redis (server clock)**; per-process fallback if Redis is down (logged) | `test_rate_limit_is_shared_by_replicas`, `test_concurrent_requests_across_replicas_never_exceed_the_limit` |
| Live updates, revocation | Redis pub/sub broker, fail-closed resync, versioned access reads (commit 6) | Unchanged | `test_realtime_redis.py` (7 tests, real Redis) |
| Care-team grants and revocations | PostgreSQL; broker re-reads access on every change | Unchanged | as above |
| Account tokens (P7-10) | - | Single-use by conditional UPDATE (exactly one winner across replicas) | `test_concurrent_redemption_succeeds_exactly_once` (PostgreSQL) |
| Concurrent registrations | Check-then-insert: a race produced a 500 | Unique-constraint violation mapped to 409 | `test_concurrent_registrations_of_one_address_create_one_account` (PostgreSQL) |
| Agent workflows | Recovered only at startup, all `queued`/`running` runs, by whichever process started; **two replicas starting together both ran the same run**; work of a crashed replica waited for that replica to restart | **Work leases**: a run is executed only by the replica holding its lease (one conditional UPDATE); a heartbeat renews it; every replica sweeps every 30 s and takes over runs whose lease expired | `test_only_one_replica_claims_an_item`, `test_concurrent_claims_have_exactly_one_winner`, `test_recovery_skips_work_owned_by_a_live_replica_and_takes_over_a_dead_one`, `test_execute_does_nothing_while_another_replica_holds_the_run` |
| Approval wake-up lost with a dead replica | The run stayed `queued` forever (also in single-process recovery) | The sweep re-sends the wake-up; the approval node reads and re-validates the decision from the database, so recovery cannot approve or reject anything | `test_lost_approval_wakeup_is_recovered_without_approving_anything`, `test_recovery_does_not_decide_a_pending_approval` |
| Document processing / deletion | Startup treated **every** `processing` document as orphaned - wrong when another replica is processing it | Leases, as for workflows | `test_document_recovery_respects_live_leases` |
| LLM concurrency (one GPU) | Process-local semaphore: N replicas allowed N x the limit | **Redis semaphore** shared by all replicas; a crashed holder's slot expires (`LLM_TIMEOUT_SECONDS + 60 s`); per-process fallback if Redis is down | `test_llm_semaphore_is_shared_by_replicas`, `test_llm_slot_of_a_crashed_replica_expires` |
| Agent checkpoints | PostgreSQL saver (`AGENT_CHECKPOINTER=auto` on PostgreSQL) | Unchanged: shared | Phase 7 recovery tests |
| Object store | S3 API, stateless | Unchanged | - |
| Notifications | Rows in PostgreSQL with a unique `dedupe_key`; delivery via the broker | Unchanged: idempotent | - |
| Graceful shutdown | Queued work cancelled, re-queued at next start | Queued work cancelled; heartbeat stops; leases expire and **any** replica takes the work over | - |

### How the leases work

`app/core/leases.py`. Columns `lease_owner` and `lease_expires_at` on `agent_runs` and `documents` (migration `0010`).

1. **Claim** before running: `UPDATE ... SET lease_owner = <this process>, lease_expires_at = now + 90 s WHERE id = ?
   AND (lease_expires_at IS NULL OR lease_expires_at < now)`. One row changed means this replica owns the item;
   zero means skip.
2. **Heartbeat:** a daemon thread renews this process's leases every 30 s (`WORK_LEASE_SECONDS / 3`).
3. **Release** when the run finishes or pauses for an approver, or when the document job ends.
4. **Sweep:** every replica, every `WORK_SWEEP_INTERVAL_SECONDS` (30 s), re-queues items still `queued`, `running`,
   `pending`, `processing` or `deleting` whose lease is free or expired. A local queue set prevents the same process
   from queueing an item twice.

Safety does not depend on the lease alone: workflow steps were already idempotent (report and approval rows are
reused), terminal statuses are never re-run, and nothing is approved or released by recovery. A replica paused for
longer than the lease (e.g. a long GC or VM freeze) could in theory overlap with the replica that took over; those
idempotency guarantees bound the effect.

`AGENT_RECOVER_ON_STARTUP=false` still disables workflow recovery entirely; it is no longer needed for multiple replicas.

## Tests

`app/tests/test_multi_replica.py` (17 tests). Replicas are simulated by distinct worker identities and separate Redis
clients; the coordinating state is only the shared PostgreSQL and Redis, which is what is under test. The PostgreSQL
concurrency tests and the Redis tests run in CI's PostgreSQL step (Redis service; the module fails in CI if
`TEST_REDIS_URL` is missing, so the tests cannot silently stop running). Local evidence (2026-11-25):
PostgreSQL + Redis 365 passed / 1 skipped; SQLite 360 passed / 6 skipped (the PostgreSQL-only tests, stated in the
output).

## Local two-replica verification (2026-11-26)

Separate API processes, not simulated identities. `scripts/verification/multi_replica/` (`setup.ps1`, `run.ps1`,
`teardown.ps1`, `scenarios.py`) starts, from the current `healthmax-backend:local` image:
* replicas **A** and **B**, sharing one PostgreSQL 16 (pgvector) and one Redis 7;
* replica **C**, which does not trust the mail certificate;
* a Mailpit sink that **requires STARTTLS** and presents a throwaway test CA (generated for the run, deleted at
  teardown).

Each scenario runs from its own tester container with its own IP, because limits are per client IP and are **not**
relaxed. The lease is 15 s and the sweep 2 s (instead of 90 s / 30 s) so takeover can be observed. Everything is
synthetic and is removed at teardown. Result on the committed scripts: **34 PASS, 0 FAIL**.

| # | Scenario | Result |
|---|---|---|
| 1 | Sign-ins alternating A/B | 10 answered, 11th (A) and 12th (B) refused 429; `Retry-After` 60; admitted again after it elapsed |
| 2 | 30 simultaneous sign-ins split over A and B | exactly **10** admitted, 20 refused (atomic Lua script on shared Redis) |
| 3 | 6 simultaneous registrations of one address over A and B | one 201, five 409, no 5xx |
| 4 | Verification over real SMTP (STARTTLS, certificate verified) | sign-in refused 403 `email_not_verified` before; mail delivered; link token in the URL fragment; confirmed on B; replay on A refused 400 |
| 5 | Password reset | identical 202 for existing and unknown address; mail only to the existing one; reset on A; the old session is refused on **B** (401); old password refused, new accepted; token replay refused |
| 6 | Per-address cap | 5 requests from two IPs, all identical 202; exactly 3 mails delivered |
| 7 | Mail certificate not trusted (replica C) | registration 201 and resend 202 unchanged; nothing delivered; log `mail.unavailable` / `SSLCertVerificationError` |
| 8 | Redis stopped, then restarted | `/readyz` 503 `degraded` (redis: Timeout) while down; sign-ins still served on A and B (per-process fallback, one `rate_limiter.redis_unavailable` each); after restart both `/readyz` 200 and the shared limit exact again (10 of 30) |
| 9 | Worker stops while holding a document lease (its row left `processing` with a live lease, as after SIGKILL) | neither replica touched it for 10 s (5 sweeps each); after expiry exactly one replica re-ran it (`documents.recovered` on A only), completed, lease released, chunk count unchanged (4 -> 4, no duplicates) |
| 10 | Logs of A, B, C | 0 occurrences of any issued token, password, synthetic address or test credential; 0 tracebacks |

What this does **not** show: a load balancer, network partitions, Redis or PostgreSQL failover, clock skew, load
across replicas, a real process kill during a running job (scenario 9 reproduces the state such a kill leaves
behind), agent-workflow takeover across processes (covered by the 17 automated tests), or the shared LLM semaphore
across processes (no LLM in the harness; covered by the Redis tests in CI).

**Not tested:** behind a load balancer, network partitions, Redis failover, PostgreSQL failover, clock skew between
replicas and the database, load at more than one replica, real infrastructure.

## Still required (infrastructure and verification)

1. A load balancer in front of the API replicas. SSE streams are long-lived; no session affinity is needed (state is
   shared), but idle timeouts must exceed the 15 s heartbeat.
2. Managed or replicated PostgreSQL with failover, and a highly available Redis (Sentinel or a managed service). Redis
   is now on the path of rate limits, the LLM limit and live updates; when it is down each replica falls back to
   per-process limits (logged) and live updates fail closed.
3. Database connection budget: replicas x (`DB_POOL_SIZE` + `DB_MAX_OVERFLOW`) plus checkpointer pools must stay below
   PostgreSQL `max_connections`.
4. `MAX_STREAMS_PER_USER` (5) is enforced per replica, so a user can hold 5 x N live connections. Acceptable for now;
   move the count to Redis if abuse is seen.
5. The agent circuit breaker is per replica (each replica decides on its own view of tool failures). Acceptable.
6. A replica load test (P7-19's capacity figure of about 10 concurrent users per process was measured for one process
   only) and a fail-over drill: kill a replica during a workflow and a document job and confirm the other completes
   both (the local tests simulate this; staging must demonstrate it).
