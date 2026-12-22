# Phase 9.1 — Object storage security

Date: 2026-11-18. Store: SeaweedFS 4.53 (`chrislusf/seaweedfs@sha256:ccad23e1…`), S3 API on the compose network.
All tests used synthetic data. No destructive operation was performed on the live store: test buckets and objects
were created by the probe and removed again.

## Revalidation results

| Requirement | Fresh isolated store | Live dev store |
|---|---|---|
| Invalid credentials rejected (`InvalidAccessKeyId` / 403) | PASS | PASS |
| Anonymous S3 request refused (HTTP 403) | PASS (health check) | PASS (`HTTP/1.1 403 Forbidden`) |
| App identity can head the bucket, put, get, presign, list and delete objects | PASS (all) | PASS (all) |
| App identity **cannot** create buckets | PASS (AccessDenied) | PASS |
| App identity **cannot** delete the HealthMax bucket | PASS (AccessDenied) | PASS |
| App identity **cannot** read, write, list or delete other buckets | PASS (AccessDenied ×4) | PASS |
| `storage-init` (admin identity) creates or verifies the bucket and checks least privilege | PASS ("created"; "authentication enforced; application identity limited…") | PASS ("exists") |
| API container holds no storage-admin, superuser, owner or Grafana secret | n/a | PASS (`docker inspect`: none has a value) |
| Filer IAM signing key in place (no "UNAUTHENTICATED" / IAM load errors) | PASS | PASS (0 warnings) |
| Readiness fails if the store accepts invalid credentials | Unit tests (`test_readiness_fails_if_the_store_accepts_invalid_credentials`) pass in both backend suites | `/readyz` storage ok |
| Existing documents intact | n/a | **16/16** backed-up objects present, 0 checksum mismatches (verified against the latest backup manifest) |

One probe step reported **FAIL** on the live store and was kept as reported: the *admin* identity's first write
into the probe's own brand-new scratch bucket returned `InternalError`. It is the known first-write behaviour of a
just-created bucket while SeaweedFS allocates its volumes: a retry succeeds, and the same step passed on the fresh
store. It concerns the test harness's admin write, not the application identity; every app-identity check passed.
The scratch bucket was removed afterwards (`buckets now: ['healthmax-documents']`).

## Root-cause investigation: stores that accepted any credentials

In Phase 9, some SeaweedFS containers started by hand accepted requests with wrong credentials. This phase
investigated it systematically.

| Experiment | Result |
|---|---|
| Hand-started stores (image entrypoint or direct `weed`, config bind-mounted or copied, with or without a filer signing key), 22 runs in total | **Open in about 10 runs, closed in about 12.** None of the 3 runs with a signing key was open, but runs without a key were also closed in 6 of 9 later trials. The behaviour is **nondeterministic**. |
| Startup timeline (wrong credentials probed every 0.5 s from container start) | When open, the store accepted wrong credentials **from the first request (≈6 s)** and **stayed open** for the whole run (up to 96 s). Once in that state it does not recover on its own. |
| A store left silent for 25 s, then probed | Was open in one run. So the state is **not caused by early requests** alone. |
| Open state, anonymous request | **Accepted (HTTP 200)**: the store is fully unauthenticated, not merely mis-checking keys. |
| Compose-managed store, **current** command, probed from the first second (2 runs) | Closed throughout |
| Compose-managed store, **previous** command without the signing key, probed from the first second (2 runs) | Closed throughout |
| All other Compose-managed starts this phase and in Phase 9 (fresh isolated ×6, live restarts ×4, drill and restore environments) | Closed in every observed case |

**Root cause: not determined.** The evidence rules out request timing, the signing key and the config location as
sole causes. The open state looks like an intermittent failure in SeaweedFS's identity loading. It is accompanied
by, but not reliably caused by, its `Failed to load IAM configuration` error. It was observed only in hand-started
containers, but the sample of Compose starts (about 13) is too small to call the Compose path immune.

### Safeguards (layered, because the cause is unknown)

1. **Container health check (new in 9.1).** The object store counts as healthy only if the cluster is up **and an
   anonymous S3 request is refused with 403**. Verified both ways:
   * on a reproduced open store the check reports **UNHEALTHY**;
   * on the live store it reports healthy.

   The API and `storage-init` start only after the store is healthy. An open store also turns unhealthy at runtime
   within about 15 s (5 s interval).
2. **`storage-init`** verifies at every deployment that invalid credentials are rejected, and fails the release
   otherwise.
3. **API readiness** re-checks every 10 minutes. If the store accepts invalid credentials, `/readyz` fails and
   *HealthMaxDependencyDown (storage)* fires.
4. **Network:** the store has no host port in production; only the API container reaches it.

**Recommended:** report the nondeterministic open state to the SeaweedFS project with the reproduction notes
above, and re-test on each SeaweedFS upgrade. A managed object store (with SSE and versioning) would remove this
class of risk.

## Credential model

| Identity | Holder | Rights |
|---|---|---|
| `healthmax-app` (`S3_ACCESS_KEY_ID`) | API | `Read`, `Write`, `List`, `Tagging` on `S3_BUCKET` only |
| `healthmax-admin` (`S3_ADMIN_*`) | `storage-init` job only | `Admin` (bucket creation and verification) |
| Backup account (`BACKUP_S3_*`) | `offsite.py` on the backup host | Separate provider/account; never the two above (enforced) |

Migration and rollback steps: docs/phase9-deployment-guide.md, "Object-store credential migration".

## Phase 9.2 update (2026-11-19)

* **SeaweedFS 4.54 adopted** (E5 resolved: 0 HIGH/CRITICAL). It was validated in this order:
  1. a fresh isolated Compose store: least privilege 0 failures, storage-init OK, closed under early probing ×2;
  2. a pre-upgrade backup;
  3. the live in-place upgrade: **18/18 documents verified** against that backup; least privilege re-verified;
     readiness OK;
  4. both drills and e2e 18/18.
* **New finding, fixed: outbound telemetry.** SeaweedFS by default reports anonymous cluster statistics to
  `telemetry.seaweedfs.com` every 24 h once 10 GiB is stored. That is an outbound data flow the HealthMax policy
  does not allow. It is now disabled with `-master.telemetry=false`; the startup log no longer announces reporting.
* **Open-store investigation continued.**
  * Hand-started stores probed from startup went open in **3/3 runs on 4.53 and 3/3 on 4.54**, so the upgrade does
    not fix it.
  * The hypothesis that bind-mounted config files were the cause was **rejected**: minutes later, bind-mounted and
    in-container configurations were both closed in 3/3 runs.
  * The root cause **remains undetermined** and is nondeterministic.
  * Compose-launched stores have remained closed in every observed run, about 17 now.
  * The safeguards are unchanged and still verified: a health check that requires 403 for anonymous requests,
    storage-init verification, and the readiness probe.