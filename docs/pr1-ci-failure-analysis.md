# PR #1 — CI failure analysis and local fixes

Date: 2026-11-24. Pull request #1 (`phase9-integration` → `main`), commit `cf4f0d17c51ffe7b717993374afb64017373da33`,
GitHub Actions run **45319059879** (first run of the current CI configuration). **Fixes are local only. Nothing is
staged, committed or pushed, and PR #1 is unchanged.**

## 1. What failed on GitHub

| Job | Step | Result |
|---|---|---|
| ML package | — | success |
| Frontend | — | success |
| Backend | Tests (PostgreSQL) | **4 failed, 296 passed** (SQLite step passed) |
| Operations config | Image signing and verification test | **failed**; earlier steps passed (verifier 48/48, re-scan 10/10) |
| Docker build, supply chain, end-to-end | — | skipped (dependencies failed) |

Failing tests and steps:
1. `test_phase9_reliability.py::test_deployed_environments_accept_complete_configuration[staging]`
2. `test_phase9_reliability.py::test_deployed_environments_accept_complete_configuration[production]`
3. `test_security_authz.py::test_production_configuration_guard`
4. `test_notifications_stream.py::test_stream_follows_access_changes_immediately`
5. Operations step `scripts/deployment/test_image_signing.py`

## 2. Root causes

### 2.1 Configuration tests (1–3): CONFIRMED, test-isolation defect

* **Mechanism:**
  * `conftest.py` copies `TEST_DATABASE_URL` into `DATABASE_URL`;
  * the PostgreSQL step uses `postgresql+psycopg://healthmax:ci-only-password@…`;
  * these tests build a staging or production `Settings` without their own `database_url`, so they inherit CI's;
  * the startup validator refuses passwords containing placeholder fragments, `ci-only` among them. **It behaved
    correctly.**
* **Why only on GitHub:**
  * the SQLite step uses `sqlite://`, which has no password;
  * the local PostgreSQL runs used the development password, which is not a placeholder.
* **Reproduced:** the unmodified `HEAD` tests against a CI-identical PostgreSQL (same pinned pgvector image,
  `POSTGRES_USER=healthmax`, `POSTGRES_PASSWORD=ci-only-password`, `POSTGRES_DB=healthmax_test`) fail with the same
  three errors.
* **Fix:**
  * an explicit synthetic, non-placeholder `database_url` in `_DEPLOYED` and in the guard test's valid configuration,
    following the existing `redis_url` pattern;
  * no validation rule or placeholder list changed.
* **Regression tests:**
  * `test_deployed_validation_is_independent_of_the_test_database_url`: the same result with CI's placeholder URL,
    SQLite, or a valid local URL in the environment;
  * `test_inherited_placeholder_database_password_is_still_refused`: an inherited placeholder password still fails,
    named and not echoed.

### 2.2 Live-stream test (4): CONFIRMED, application race in the event broker

* **Mechanism:**
  1. The broker filters each event against the subscriber's `patient_ids` **at publish time** (`_fan_out`).
  2. A caregiver's open stream refreshes `patient_ids` only after it has processed the `care_team` event, through a
     database read in a worker thread.
  3. A reading saved immediately after the grant could be published before that refresh, filtered against the old
     (empty) set, and **dropped**.
  4. Faster on a 2-CPU runner, the race lost.
* **Impact:** a newly granted caregiver could miss the live "new readings" signal for a reading saved in the first
  moment after the grant.
  * The REST API (the source of truth) always served it correctly.
  * **No data leaked, and no access control failed.**
* **Proof that it is the application, not timing alone:** the new deterministic test
  `test_broker_applies_access_changes_before_later_events` fails against the original broker
  (`['care_team'] != ['care_team', 'measurements']`) and passes with the fix.
* **Fix:**
  * the `care_team` event carries a server-generated `access` routing field (member, patient, granted);
  * `_fan_out` applies it to that member's subscriptions under the broker lock, **before** any later event is
    filtered;
  * revocation is applied the same way, so it now also takes effect sooner;
  * the stream still re-reads the authoritative set from the database on `care_team` and every 30 s;
  * `access` is stripped from what the browser receives.
* **Redis path (added after real-Redis integration testing, §4.1):** two more defects were found and fixed.
  * **A revocation missed during a Redis reconnect was not recovered (CONFIRMED, unauthorised signal).**
    * Redis pub/sub does not buffer messages for a disconnected listener.
    * A revocation published while a backend's listener was reconnecting was therefore lost.
    * After the reconnect, that caregiver's open stream still received "new readings" signals for the patient,
      until the 30 s re-check. The signals carry IDs, counts and metric names, never values.
    * Reproduced with the previous listener: `assert ['measurements'] == []`.
    * Fix: after a reconnect the broker fails closed. Every subscription's patient set is cleared, and each is sent
      a `care_team` event with `resync: true`. The stream re-reads access on that event, and the browser just
      refreshes its care-team queries.
  * **The listener's connection was not closed on cancellation.** Redis still listed a subscriber after the task
    ended. Fix: the pub/sub and client are closed in `finally` on errors and on cancellation.
* **Stale-read hardening (same subsystem):**
  * The race: the stream re-reads access in a worker thread. A revocation applied by the broker during that read
    could be overwritten by the older result, re-adding the patient for a moment.
  * Fix: subscriptions carry an `access_version`. `broker.set_patients` stores a read only if no access change
    happened meanwhile; otherwise the stream reads again.
  * The stream now subscribes **before** its first access read, so no change can fall between the two; until that
    read is stored it has no patients (fail closed).
  * New deterministic test: `test_a_stale_access_read_cannot_undo_a_revocation`.
* **Test hardening (as requested):** the stream test now:
  * checks the grant and the measurement responses (201 each);
  * verifies the reading was stored;
  * waits for the specific event up to a bounded 15 s deadline (stream `max_seconds`), stopping as soon as it arrives,
    instead of a fixed 2.5 s window;
  * prints diagnostics (events and responses);
  * keeps the ordering assertion;
  * asserts that `access` is never sent to the client.

### 2.3 Image-signing test (5): CONFIRMED, Linux permission defect in the harness

* **Mechanism:** Python's `tempfile.mkdtemp` creates the disposable key folder with mode 0700, owned by the runner
  user. The cosign image runs as its own non-root user, which cannot enter that folder on Linux:
  `stat cosign.key: permission denied`. Docker Desktop on Windows ignores Unix permissions on bind mounts, so it
  passed locally.
* **Reproduced:** the original test in a CI-equivalent Linux environment fails with the same error. The environment:
  * Docker 29.10.0 in Docker (real Linux file system);
  * a non-root `runner` user (uid 1001) in the `docker` group;
  * the repository mounted read-only.
* **Fix:**
  * key-handling containers run as the invoking user (`--user <uid>:<gid>`, `HOME=/tmp`) on POSIX systems;
  * the directory stays 0700 and the private key 0600;
  * only the public key is set to 0644;
  * nothing runs as root or with wider permissions;
  * Windows is unchanged.
* **New Linux-only check:** the directory is 0700, the private keys are 0600, and the process is not root.
* **Cleanup:** still in a `finally` block. Verified: 0 key folders, 0 containers, 0 networks left.

### 2.4 PostgreSQL log findings

| Finding | Status | Explanation |
|---|---|---|
| 88 × `FATAL: database "healthmax" does not exist` | **CONFIRMED, CI configuration noise; not a test cause** | The service health check ran `pg_isready -U healthmax` without `-d`, so it probed a database named after the user every 5 s. `pg_isready` still reports "accepting connections", so CI proceeded; the tests used the correct `healthmax_test`. Fixed: `-d healthmax_test`. Verified locally: **0 FATAL** lines in a full run |
| 1 × `duplicate key … uq_measurement_identity` (manual heart rate) | **CONFIRMED, expected** | Produced by `test_health_api.py::test_duplicate_reading_conflicts`, which posts the same reading twice and expects 409 (the application catches the `IntegrityError`). The same single error appears in the fully passing local run; it is the only test that inserts a duplicate manual reading, and it runs just before the stream tests (file order matches the timestamps). The uniqueness constraint and duplicate protection are unchanged |
| Database name mismatch | Same as the first row | Only the health check used the wrong name. `TEST_DATABASE_URL` and the migration steps use `healthmax_test` (or their own `healthmax_roles_ci`) |

No schema or constraint was modified, and no database error was hidden or ignored.

## 3. Files changed (local, uncommitted)

| File | Change |
|---|---|
| `backend/app/realtime/broker.py` | Apply care-team access changes during fan-out, before later events are filtered; fail-closed resync after a Redis reconnect; close listener connections; `access_version` + `set_patients` |
| `backend/app/services/user_service.py` | `care_team` event carries the server-side `access` routing field |
| `backend/app/api/v1/stream.py` | Strip `access` from client events; subscribe before the first access read; versioned re-reads |
| `backend/app/tests/test_notifications_stream.py` | Hardened stream test; deterministic broker regression tests (grant/revoke, stale read) |
| `backend/app/tests/test_realtime_redis.py` | **New:** 7 integration tests against a real Redis (skipped locally without `TEST_REDIS_URL`; fails in CI if it is missing) |
| `backend/app/tests/test_phase9_reliability.py` | Explicit synthetic database URL; two new isolation regression tests |
| `backend/app/tests/test_security_authz.py` | Explicit synthetic database URL in the guard test |
| `scripts/deployment/test_image_signing.py` | Containers as the invoking user on POSIX; Linux key-privacy check |
| `.github/workflows/ci.yml` | Health check names `healthmax_test`; backend job gets a Redis service (same pinned image as Compose) and `TEST_REDIS_URL`, so the Redis tests run in both test steps |
| `docs/pr1-ci-failure-analysis.md` | This report |

## 4. Test evidence (local; **not** GitHub CI)

| Test | Environment | Command / setup | Result |
|---|---|---|---|
| Original 3 configuration tests | CI-identical PostgreSQL (`ci-only-password`), `HEAD` code | `pytest <3 tests>` | **3 FAILED** (reproduction) |
| New broker regression test vs the original broker | SQLite, `HEAD` code + new test | `pytest …::test_broker_applies_access_changes_before_later_events` | **FAILED** (proves the race) |
| Original signing test | Linux Docker-in-Docker, uid 1001 | `python3 test_image_signing.py` (HEAD) | **FAILED**: `stat cosign.key: permission denied` (reproduction) |
| Fixed: 4 originally failing + 5 new tests + whole stream file | CI-identical PostgreSQL, `--cpus 2` | `pytest -rA …` | **19 passed** |
| Full backend, PostgreSQL | CI-identical PostgreSQL, `--cpus 2`, compose file mounted | `ruff check`, `ruff format --check`, `mypy app`, `pytest -q -rs` | ruff clean, 168 files formatted, mypy 0 issues (135 files); **305 passed, 0 skipped, 0 failed**; exit 0; 0 FATAL in the database log |
| Full backend, SQLite | `--cpus 2` | `pytest -q -rs` | **303 passed, 2 skipped, 0 failed** (skips: `test_stream_capacity.py:22` "needs a real connection pool", `test_document_intelligence.py:507` "PostgreSQL only"); re-run after the final edits on the 3 changed test files: all passed |
| Stream stress | CI-identical PostgreSQL, **`--cpus 1`** | 20 × (stream test + broker test) | **20/20 runs passed** |
| Image signing, fixed | **Linux** Docker-in-Docker, uid 1001 | `python3 /repo/scripts/deployment/test_image_signing.py` | **14/14** (includes the key-privacy check); exit 0; no leftovers |
| Image signing, fixed | Windows Docker Desktop | same | **13/13** (no regression) |
| Verifier / re-scan / preflight | host | `test_verify_image.py`, `test_go_stdlib_crosscheck.py`, `test_preflight.py` | 48/48, 10/10, pass |
| Ops script lint | ruff 0.17.5 | `ruff check scripts`, `ruff format --check scripts` | clean |
| Workflow lint | actionlint 1.7.12 | all workflows | clean |
| Compose | base; monitoring + grafana; production overlay (dummy digests) | `docker compose config --quiet` | all valid |
| Frontend | host | tsc, ESLint, Vitest | clean, clean, 62/62 |
| Gitleaks 8.30.1 | changed files (isolated copy); full history | `dir` / `git` | no leaks / no leaks |

The rows above were run before the Redis validation. §4.2 holds the final re-run on the complete change set.

### 4.1 Real-Redis integration tests (local; **not** GitHub CI)

The Redis was a disposable `redis:7-alpine` container, the same digest as `docker-compose.yml`. It was
password-protected, on an isolated Docker network, and removed afterwards. **No in-memory stand-in was used.**

Command:
`docker run --rm --cpus 2 --network p-it-net -e TEST_DATABASE_URL=… -e TEST_REDIS_URL=redis://:…@p-redis-it:6379/15 healthmax-backend:dev pytest -rA app/tests/test_realtime_redis.py`

| Requirement | Test | Result |
|---|---|---|
| Newly granted caregiver receives the following reading; a reading published immediately after the grant is not dropped; revocation blocks later readings; nothing afterwards | `test_grant_then_immediate_reading_then_revocation` | PASS (`['care_team','measurements']`, then `['care_team']`, then `[]`; 0 dropped) |
| No replay after revocation or for new subscriptions | `test_no_replay_for_new_or_revoked_subscribers` | PASS |
| Several subscribers (2 patients, 2 caregivers, 1 administrator) receive only their own events | `test_several_subscribers_receive_only_their_events` | PASS (administrator receives nothing) |
| Ordering | `test_event_order_is_preserved` (100 readings) | PASS (`1..100` in order) |
| Reconnect causes no unauthorised delivery | `test_reconnect_does_not_deliver_after_a_missed_revocation`: the listener connection is killed (`CLIENT KILL TYPE pubsub`); a revocation is published while it is away (`PUBLISH` reached **0** receivers); then a reading | PASS after the fix. **Before the fix: FAILED, `['measurements'] == []`** (the revoked caregiver received the signal) |
| Cleanup and connection closure | `test_cleanup_closes_subscriptions_and_connections` (50 publishes; then cancel) | PASS after the fix: 0 subscriptions, `PUBSUB NUMSUB` 0, client count back to baseline, no connection build-up from publishing. **Before the fix: FAILED** (the subscription stayed open) |
| Full HTTP path (API commit → Redis → listener → open stream); control messages carry no values | `test_http_stream_over_redis_grant_reading_revoke`: every raw channel message captured | PASS. Signals are `care_team, measurements, care_team`, with no reading after the revocation. Each `care_team` message has exactly `{type, users, status, access}`, with `access` = `{member, patient, granted}`. The reading values (187, 188) appear nowhere on the channel, and `access` is never sent to the browser |

### 4.2 Final re-run on the complete change set (local; **not** GitHub CI)

| Check | Environment / command | Result |
|---|---|---|
| Backend lint and types | `ruff check app migrations`, `ruff format --check app migrations`, `mypy app` | clean; 169 files formatted; mypy 0 issues (135 files) |
| Full backend, PostgreSQL + Redis | CI-identical PostgreSQL (`ci-only-password`), real Redis, `CI=true`, `--cpus 2`; `pytest -q -rs` | **313 passed, 0 skipped, 0 failed**; exit 0. Database log: **0 FATAL**; 1 expected `uq_measurement_identity` error (§2.4) |
| Full backend, SQLite + Redis | `TEST_DATABASE_URL=sqlite://`, real Redis, `CI=true`, `--cpus 2` | **311 passed, 2 skipped, 0 failed** (the same two PostgreSQL-only skips) |
| Stream stress | CI-identical PostgreSQL + Redis, **`--cpus 1`**, 20 × (4 stream tests + 3 broker tests + 7 Redis tests) | **20/20 runs passed** |
| Image signing | **Linux** Docker-in-Docker 29.10.0, uid 1001; CI's two `docker build` steps then `python3 scripts/deployment/test_image_signing.py` | **14/14** (including key privacy); exit 0; 0 temporary files, 0 containers, 0 networks left |
| Verifier / re-scan / preflight | host | 48/48, 10/10, 0 failures |
| Script lint | ruff 0.17.5 | clean, 14 files formatted |
| Frontend | `tsc --noEmit`, ESLint, Vitest | clean, clean, **62/62** (10 files) |
| Workflow lint | actionlint 1.7.12 | clean |
| Compose | base; monitoring + grafana; production overlay (dummy digests) | all valid |
| Gitleaks 8.30.1 | the 10 changed files (isolated copy); full git history | no leaks / no leaks |

### 4.3 GitHub-equivalent end-to-end job (local; **not** GitHub CI)

* **Environment:**
  * Docker-in-Docker 29.10.0 limited to **2 CPUs / 7 GB**, the private-repository runner size;
  * a disposable copy of the working tree, normalised to LF as a GitHub checkout is;
  * the developer `.env` and the running development stack were not touched;
  * everything was removed afterwards.
* **Steps (same order and commands as the `e2e` job):**
  1. Create the CI `.env` from `.env.example` with the same `sed` lines: generated secrets, **`LLM_PROVIDER=none`**,
     `BACKEND_CPUS=2`.
  2. `docker compose up -d --build --wait --wait-timeout 300`: all services healthy; the backend reports LLM
     provider `none`.
  3. API runs as a non-superuser: **OK**.
  4. Trivy 0.69.3 (pinned digest), fixable HIGH/CRITICAL, on the backend, frontend and proxy images: **all 3 PASS**.
  5. CycloneDX SBOMs: produced.
  6. Playwright 1.65.0, chromium, the repository's `playwright.config.ts`, `CI=true` (1 retry allowed, 1 worker):
     **18 passed, 0 failed, 0 flaky, 0 skipped** (4.6 min).
* **Coverage of the requested areas:**
  * **startup without an AI model:** the stack comes up healthy;
  * **authentication and roles:** `auth-flow`, `monitoring`;
  * **navigation:** `phase6` phone layout, `regression`;
  * **caregiver access and revocation:** `monitoring`, `phase6`, `regression`;
  * **measurements:** `monitoring`, `ml`;
  * **document and RAG fallback:** `documents`. Cited, quote-only answers that open the page, and the fixed refusal
    for unanswerable questions;
  * **agents without an LLM:** `agents`, which passed in 11.7 s;
  * **error messages:** `anatomy` (failed model, retry), `regression` (polling fallback);
  * **console and request errors:** `anatomy` (no failed requests or errors), the axe-core check;
  * **patient-data exposure:** caregiver read-only access and revocation, plus the backend tests above.
* **Specs:** no test was skipped or weakened, and none needed changing. The existing specs already accept the
  extractive answers (`ci.yml`: "answers are quote-only (extractive), which the e2e tests accept").
* **Stack logs after the run:**
  * backend: 1,365 lines; **0 tracebacks, 0 error/critical, 0 warning**;
  * status codes: 200 × 1227, 201 × 26, 202 × 3, 400 × 10, 401 × 14; **no 5xx**. The 4xx responses are the specs'
    deliberate negative cases (authentication 14, client errors 10);
  * frontend: 0 error lines.
* **Differences from GitHub:**
  * Playwright ran in the official `mcr.microsoft.com/playwright:v1.65.0-noble` image, with Node 26.13.1 and its
    bundled chromium. GitHub uses `setup-node` 24 plus `npx playwright install --with-deps chromium`; it is the same
    Playwright version and browser build.
  * The secret scan was run separately (§4.2).
  * The SBOM upload is a GitHub-only action.

## 5. Remaining uncertainties

* **GitHub CI is not confirmed green.** All evidence above is local. The next PR run is the real test.
* The `e2e` job's Trivy gate runs on freshly built images. Locally 0 fixable HIGH/CRITICAL (2026-11-24), but
  advisory databases change daily.
* The Redis service is new in the backend job. Its health check (`redis-cli ping`) and `TEST_REDIS_URL`
  (`redis://localhost:6379/15`) follow the existing PostgreSQL service pattern, but have only been validated locally
  and by actionlint.
* The reconnect resync briefly stops patient signals for all of a process's open streams, until each has re-read its
  access (one database read each). The REST API is unaffected, and readings published while Redis was unreachable
  were already lost before this change.

## 6. Readiness for commit review

The fixes are **ready for a separate sixth-commit review**: 10 files (9 earlier, plus `test_realtime_redis.py`),
tests and lint green locally, no secrets. Proposed message:

`fix(ci,realtime): isolate deployed-config tests from CI database URL, fix care-team stream races incl. Redis reconnect, Linux-safe signing test, CI Redis service`
