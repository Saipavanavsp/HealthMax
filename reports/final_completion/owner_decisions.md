# HealthMax - Owner decisions (prepared 2026-11-26)

Three decisions belong to the owner. Each section gives the facts found in the repository, the options, and a
recommendation. **Nothing below has been decided or applied.** Record the choice, date and name in the "Decision"
line of each section; the developer then implements it (estimates are for development and tests only).

---

## Decision A - Registration response for an address that is already registered

### Current behaviour (verified in code, `backend/app/services/auth_service.py:register_user`)

`POST /api/v1/auth/register` answers **409 "An account with this email already exists."** for a registered address,
and 201 (account created) otherwise. The 409 path returns **before** the Argon2 password hash, so the two answers
also differ in timing (an unknown address costs one Argon2 hash; a known one does not). Rate limit: 10 per minute
per IP (sliding window, shared across replicas).

Every other account endpoint is already uniform: password-reset and verification requests answer 202 identically,
change-email answers 202 identically, and sign-in returns the same 401 for an unknown account and a wrong password
(with a dummy hash to equalise timing).

**Related path found during this review (AUTH-ENUM-2, Low):** sign-in answers **423 "temporarily locked"** after 5
wrong passwords for an *existing* account; an unknown address never locks, so 5 attempts followed by a 423 also
confirm that an account exists. This is the enumeration side of the accepted finding P7-08 (targeted lockout). It is
not fixed by decision A; a fix (answer 401 while locked and tell the user by e-mail) is a separate product choice.

### Options

| | Option 1: keep 409 | Option 2: uniform "Check your inbox" (202) |
|---|---|---|
| Account enumeration | Anyone can test whether an address is registered (10/min/IP; more with many IPs). For a health application, knowing that a person *uses* it is itself sensitive | Removed for registration: same status, body and (with an equalising hash) timing for every address |
| User experience | Immediate, clear message on the sign-up form | The user always reads "check your inbox". A new user gets the confirmation link; an existing user gets an e-mail "you already have an account - sign in or reset your password" |
| E-mail delivery | No extra mail | One extra transactional e-mail per duplicate sign-up; relies on a working provider (S7). Without mail, a person who forgot they registered gets no hint |
| Abuse | Enumeration at the rate limit | An attacker can make HealthMax send "you already have an account" mails to a victim: capped by the existing per-address limit (3 per window, silently dropped beyond) |
| Staging/production impact | - | Small: verification is already **mandatory** there, so a new account cannot sign in before opening the link in either option |
| Local development / demo | Sign-up signs in immediately | Needs a switch: with `REQUIRE_EMAIL_VERIFICATION=false` the uniform answer cannot sign the user in. Proposal: uniform behaviour tied to `REQUIRE_EMAIL_VERIFICATION=true` (staging/production), current behaviour in local development |
| Implementation | none | Backend: 202 path for both cases, equalising hash, "already registered" mail template, audit reason, per-address throttle. Frontend: register form shows the inbox notice when verification is required. ~1 day |
| Tests required | existing | Identical status/body for new vs. existing address; timing within tolerance; mail content for both; per-address throttle; no account created twice under a race; E2E sign-up path in both modes; frontend unit tests |

### Recommendation

**Option 2 in staging and production** (tied to `REQUIRE_EMAIL_VERIFICATION=true`), keeping the current local
behaviour. Reason: it closes the last enumeration path in the account e-mail flows at little UX cost, because
verification already forces a trip to the inbox there. Also decide separately on AUTH-ENUM-2.

**Decision:** _(owner, date)_

---

## Decision B - Object-store (SeaweedFS) storage budget

### Facts (measured 2026-11-26, local development machine)

| Item | Value |
|---|---|
| Store configuration | `weed server`, `-master.volumeSizeLimitMB=512`, `-volume.max=${SEAWEEDFS_VOLUME_MAX:-8}` (new setting; default = previous behaviour) |
| Volume slots | **8 of 8 allocated** (7 for `healthmax-documents`, 1 default collection), 0 free (finding SW-1) |
| Document bucket | 7 volumes, **0.8 MB used** (23 synthetic objects); remaining capacity ~3.76 GB (`scripts/backup/storage_capacity.py`) |
| Maximum the current budget can ever hold | 8 x 512 MB = 4 GB in total; the bucket ~3.5-3.76 GB |
| Local backups | 14 backup sets, ~100 MB |
| Disk | Docker data disk is backed by drive C: (461 GB free). **This is a developer laptop, not a staging host**; staging disk size is unknown until the host exists (S11) |

So no capacity can be derived for staging or production yet. A template follows.

### Template (fill in when the host is known)

| Input | Symbol | Example (not a recommendation) |
|---|---|---|
| Expected document volume after 12 months | D | 10 GB |
| Growth headroom factor | g | 2 |
| Free disk on the data volume | F | from the host |
| Local backup retention (sets x size) | B | 14 x (D + DB size) |
| Reserve kept free on the disk | R | 15 % of the disk (the existing `HealthMaxDiskSpaceLow` threshold) |

* Measured on an isolated 4.55 store (2026-11-26): **a new bucket reserves 7 slots at its first write** (8 -> 15 used),
  and the default collection holds 1. So: `SEAWEEDFS_VOLUME_MAX = max(ceil(D x g / 0.5 GB), 7) + 1 + 7`
  (the bucket's growth, the default collection, and one spare bucket's reservation, e.g. for a restore test).
  Example: ceil(10 x 2 / 0.5) + 1 + 7 = **48 slots**, i.e. up to 24 GB.
* Check: `SEAWEEDFS_VOLUME_MAX x 0.5 GB + B + database + R <= disk size`. If not, lower D or enlarge the disk.
* **Warning threshold:** 25 % of the bucket's maximum capacity left (`OBJECTSTORE_CAPACITY_WARNING=0.25`).
* **Critical threshold:** 10 % left (`OBJECTSTORE_CAPACITY_CRITICAL=0.10`).
* **Reserve:** keep >= 15 % of the disk free (existing alert) and never set the slot budget above what the disk can hold.
* **Monitoring (implemented 2026-11-26, local):** `scripts/backup/storage_capacity.py` writes textfile metrics;
  alerts `HealthMaxObjectStoreCapacityLow` / `Critical` / `CheckStale` (promtool-tested); runbook in
  `docs/phase9-observability.md#healthmaxobjectstorecapacitylow`. Schedule it hourly next to the backup.
* **Retention and clean-up:** documents are user data; nothing is deleted to free space. Account erasure already
  removes a user's documents. Old local backups are pruned with `backup.py --keep N` only after the off-host copy
  is confirmed.
* **Recovery when full:** raise `SEAWEEDFS_VOLUME_MAX` (with disk), `docker compose up -d objectstore` (restart,
  data kept), re-run the capacity script (it reports UNKNOWN for a few seconds until the volume server registers).
  **Tested on an isolated store (2026-11-26):** with 8/8 slots a new bucket's write failed (SW-1 reproduced); after
  raising to 20 and restarting, slots 8/20, a new bucket wrote successfully, and 5/5 earlier objects matched their
  checksums. **Lowering** the value below the slots in use is untested - do not lower it on a live store.
* **Production:** a managed object store (with SSE, versioning, no slot model) remains the recommendation
  (`docs/phase9-production-architecture.md`); then this decision only applies to staging.

### Recommendation

For **local/demo**: keep 8 (current data uses 0.02 % of it). For **staging**: set the value from the template once
the host's disk is known (S11); the example 48 slots needs ~24 GB for objects plus backups, the database and the
15 % reserve. Approve the thresholds 25 % / 10 %.

**Decision:** _(owner: value of SEAWEEDFS_VOLUME_MAX per environment, thresholds, date)_

---

## Decision C - Proxy finding E10 (go-jose v3 HIGH in Caddy, no upstream fix)

### Facts (re-checked 2026-11-26 against the Go module proxy)

* `github.com/go-jose/go-jose/v3` newest **v3.0.5** (2026-03-31) - the affected version; v4 is 4.1.9.
* Caddy newest **v2.11.9** (the pinned version); `smallstep/certificates` newest **v0.30.2** (2026-03-19).
* go-jose v3 enters Caddy through `caddytls -> caddypki -> smallstep` (internal CA). Every HTTPS build links it; a
  build without it is not feasible (a scratch build with `go.step.sm/crypto` v0.92.1 does not compile against
  smallstep v0.30.2). Full analysis: `docs/decisions/E10-proxy-go-jose-decision-record.md` §9.
* Exposure: the proxy is the **internet-facing** component in staging/production. With `TLS_MODE=acme` the ACME client
  does not import go-jose v3, but whether the vulnerable functions are reachable in ACME mode still needs a
  security reviewer's confirmation (§9.4).
* Compensating controls in place: patched build (fixable `x/net` removed), read-only container, only
  `NET_BIND_SERVICE`, admin API off, Alpine packages upgraded at build, weekly re-scan.
* Today's scan: `healthmax-proxy:local` 0 CRITICAL / **1 HIGH (E10, no fix)** / 5 MEDIUM / 1 UNKNOWN.

### Options

| | A: wait for upstream | B: accept with conditions | D: managed edge / other proxy |
|---|---|---|---|
| What | Keep Caddy; re-pin within 7 days of a smallstep + Caddy release that moves to go-jose v4 | Owner signs a time-limited acceptance (<= 90 days) after a security reviewer confirms reachability and conditions | Terminate TLS at a managed load balancer/CDN (or another proxy), Caddy internal-only or removed |
| Blocks staging? | No (staging may run while waiting; the record allows it) | No | No |
| Blocks production? | **Yes**, until fixed | No, if signed and within expiry | No |
| Risk | Unknown timeline (no upstream activity since March) | Residual HIGH in the internet-facing component for the acceptance period | New provider, new config, new TLS/HSTS/header tests; cost |
| Work | Weekly re-scan (exists) | Reviewer time; conditions (monitoring, expiry, re-check) | Infrastructure + proxy tests rewritten; 2-5 days plus provider setup |
| Rollback | n/a | Withdraw acceptance -> back to A | Keep the Caddy configuration; switch DNS back |
| Cost | none | reviewer | provider fees (unknown until chosen) |

Option C (build Caddy without the affected module) was investigated and is **not feasible**.

### Recommendation

Proceed to **staging under A** (E10 does not block staging). Before production: have the security reviewer answer
§6.1 of the record; then choose **B** with an expiry of at most 90 days if the reviewer confirms the code path is not
reachable in ACME mode, otherwise **D**. E10 stays **open** in every case until upstream fixes it: acceptance is not
resolution.

**Decision:** _(owner + security reviewer, date, expiry if B)_
