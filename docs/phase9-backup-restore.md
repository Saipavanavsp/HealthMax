# Phase 9 — Backup, restore and disaster recovery

## Status (2026-11-18)

| Capability | Status |
|---|---|
| Backup and isolated restore | Implemented and drilled five times with synthetic data. |
| Encryption (age) | Implemented and verified with **ephemeral test keys**: the encrypted drill passed, the recovery key decrypts, and wrong keys and tampering are rejected. |
| Off-host copies | Implemented and verified against a **disposable local test store** (versioning, object lock, deletion refused). The upload used a synthetic archive only. |
| Real destination | **Not configured.** No real backup has been uploaded anywhere. |
| Real key pairs | **Not generated.** The operator must create them offline (see "Encryption keys"). |
| Point-in-time recovery | Not implemented. |
| Real production recovery | Not performed. |

The audit finding A-01 ("no backups") is addressed for the single-host Compose deployment.

## Phase 9.1 closure (2026-11-18): fresh results on the final working tree

| Check | Result |
|---|---|
| Two public recipients required | PASS: one recipient refused (exit 2) |
| Private key as a recipient refused | PASS: a file containing `AGE-SECRET-KEY…` refused (exit 2) |
| Encryption without recipients refused | PASS |
| Encrypted drill (`drill.py --encrypted`) | **PASS**: 348,039 rows, 16/16 objects, synthetic sign-in 200 with 3 readings; age header present; plaintext removed; no plaintext markers; **recovery key decrypts**; **wrong key rejected**; **tampered archive rejected** |
| Temporary extraction and key cleanup | PASS: 0 `.restore-tmp*` folders, 0 leftover archives, 0 temporary key folders |
| Plaintext drill | PASS: 348,050 rows, 16/16 objects, sign-in OK |
| Restore confirmation and live protection | PASS: live project refused; wrong confirmation refused; existing restore environment not reused; tampered dump rejected; encrypted archive without `--identity` refused |
| Off-host rules (no destination configured) | PASS: unconfigured, application key, application admin secret, application endpoint, non-encrypted file, wrong extension and checksum mismatch are all refused, with nothing uploaded |
| Off-host destination checks (disposable **local** test store, synthetic header-only archive) | PASS: plain bucket refused; versioned bucket without lock refused; locked bucket accepted, re-downloaded and verified; delete of the protected version refused (`AccessDenied`) |
| Preflight of the external configuration | `scripts/deployment/preflight.py` validates the recipients file (public keys only, ≥ 2) and the local rules of the off-host config without contacting the destination. It reports **BLOCKED** today. |

**Key material used in tests:** the encrypted drill creates two **throwaway test key pairs** inside a network-less
container and destroys them with the test archive. This is needed to prove that wrong keys and tampering fail.
No operational keys were generated, requested or handled, and all other tests use fake public-key strings or
header-only synthetic archives.

**Off-site backup readiness: NOT claimed.** No real recipients, destination or credentials exist; see below.

### Authorized external backup workflow (run only after written approval)

Prerequisites, provided through the approved secret manager (never in chat or the repository):
* the two **public** recipients;
* `infrastructure/backup/backup-offsite.env`, with a backup-only account, endpoint, region and bucket;
* the bucket created with object lock and default retention.

The private keys stay with their custodians.

1. Run `python scripts/deployment/preflight.py --environment staging`. The Backups section must show PASS for the
   recipients and the local off-host checks.
2. After **explicit approval to contact the destination**, create the encrypted backup:
   `python scripts/backup/backup.py --encrypt`.
3. Upload: `python scripts/backup/offsite.py --latest --config infrastructure/backup/backup-offsite.env`. It checks
   versioning, object lock and retention, uploads, and **re-downloads and verifies the sha256**.
4. On the **recovery machine** (not the backup host), download the archive from the bucket with read access, and
   compare its sha256 with the `.json` record.
5. Restore in isolation with the **primary** key from offline media:
   `python scripts/restore/restore.py <archive> --identity <media>/primary.key --project healthmax-recovery-test --teardown`.
6. Repeat the decryption with the **recovery** key (`--identity <media>/recovery.key`).
7. Retention: attempt to delete the uploaded version with the backup account. It must be refused. Record the
   retain-until date.
8. Record the dates, people, sizes, durations and results in this document. Only then may off-site backup be
   reported as verified.

## What is backed up

| Data | How | Where in the backup |
|---|---|---|
| PostgreSQL `healthmax` database (all 34 tables, pgvector embeddings, LangGraph checkpoints, Alembic revision) | `pg_dump -Fc -Z 6` inside the db container: one consistent snapshot, no credentials on the host command line | `db.dump` |
| Uploaded documents (SeaweedFS S3 bucket) | Every object copied by `scripts/backup/objects.py` in a one-off backend container, sha256 per object | `objects/data/…`, `objects/objects.json` |
| Integrity and comparison data | sha256 of the dump and the object manifest, `pg_restore --list` TOC count, exact per-table row counts, Alembic revision, PostgreSQL version | `manifest.json` |

Not backed up, by design:

* **Database roles and passwords.** They are recreated by `infrastructure/docker/postgres-roles/roles.sql`
  from the secret store. Backups therefore contain no credentials, not even password hashes of database roles.
* **Redis.** It only holds cache entries, rate-limit counters and pub/sub messages; it starts empty after a restore.
* **Model artifacts.** They ship in the backend image and are checksum-verified at startup.
* The test database `healthmax_test`.

Backups **do** contain health data, including application password hashes and document contents. In production,
always use `--encrypt` (see "Encryption").

## Commands

```powershell
# Back up the running stack -> backups/<UTC timestamp>/   (backups/ is git-ignored)
python scripts/backup/backup.py
python scripts/backup/backup.py --out D:\hm-backups --keep 14    # retention: newest 14 complete backups

# Restore into an ISOLATED compose project and validate (prompts for the backup name)
python scripts/restore/restore.py backups/20261117T155757Z
python scripts/restore/restore.py backups/20261117T155757Z --confirm 20261117T155757Z --teardown

# Full drill: synthetic account + readings -> backup -> isolated restore -> login check -> teardown
python scripts/restore/drill.py
python scripts/restore/drill.py --encrypted        # same, through age with ephemeral TEST keys (destroyed after)

# Production form: encrypted archive, plaintext removed, then the verified off-host copy
$env:BACKUP_AGE_RECIPIENTS_FILE = "C:\healthmax\age-recipients.txt"      # public keys only
python scripts/backup/backup.py --encrypt --keep 14                      # -> backups/<name>.tar.age (+ .json record)
python scripts/backup/offsite.py --latest --config infrastructure/backup/backup-offsite.env
# Restore an encrypted archive with a private key from offline media
python scripts/restore/restore.py backups/<name>.tar.age --identity E:\keys\primary.key
```

The scripts need only Python 3.10+ (standard library) and Docker Compose on the host. They talk to the stack
through `docker compose` and never put a password on a command line. Error output is filtered for the secret values
in `.env` before it is printed.

## Restore safety rules (enforced by `restore.py`)

| Rule | How it is enforced | Tested |
|---|---|---|
| Never overwrite the live database | Target project `healthmax` is refused (exit 2). Restores go to a separate compose project (default `healthmax-restore`) with its own volumes and **no host ports**. | ✅ refused |
| Explicit confirmation | The operator must type the backup name, or pass `--confirm <name>` for unattended drills. A mismatch exits 2 before anything is created. | ✅ refused |
| No silent reuse of an earlier restore | If the target project already has containers or volumes, the restore stops unless `--replace` is given. | ✅ refused |
| Integrity before restore | The sha256 values of `db.dump` and `objects.json` must match the manifest. Each object file is checked again before upload. | ✅ a tampered dump (one flipped byte) was rejected |
| All-or-nothing database restore | `pg_restore --single-transaction --exit-on-error` | Used in the drill |
| Validation, not just "file exists" | Exact row count per table; Alembic revision; every object present with the same sha256; API `/readyz` all ok as the **least-privilege role**; optional sign-in of a synthetic account | ✅ see drill |

## Drill results (measured, 2026-11-17, Windows 11 / Docker Desktop, local SSD)

Data: the development database (synthetic data from tests and demos only), plus a drill account seeded by
`drill.py`. That account is `restore-drill-…@example.org` and has three synthetic heart-rate readings.

| Measure | Result |
|---|---|
| Backup duration | **3.3 s** (dump 10,278,176 bytes, 267 TOC entries readable, 34 tables, 285,724 rows; 13 objects, 26,572 bytes) |
| Restore + validation, end to end | **24.8 s** |
| — infrastructure start + roles | 7.4 s |
| — `pg_restore` | 1.8 s |
| — row-count + Alembic validation | 0.4 s, **34/34 tables match, 285,724 rows, revision 0008** |
| — objects import + verify | 3.5 s, **13/13 present, 0 checksum mismatches, 0 extra** |
| — API start on restored data + probes | 11.6 s, `/readyz`: database, redis, storage, models, agent_checkpoints all `ok` |
| Synthetic sign-in on the restored API | **HTTP 200**, the account sees exactly **3** readings |
| Negative tests | live project refused; wrong confirmation refused; tampered dump rejected; existing restore project refused |
| Secrets in backup metadata (`manifest.json`, reports, compose override, metrics) | none of the 8 secret values from `.env` found |

**Second drill (2026-11-18), after the Stage 7 container hardening.** PostgreSQL now runs as the non-root
`postgres` user on a read-only root filesystem with no capabilities. The first attempt **failed**: on the fresh
restore volume, the hardened object store (root without capabilities) could not write `/data`, which a fresh volume
gives to the image's `seaweed` user. The live volume had masked this because its files are root-owned. The fix
added `DAC_OVERRIDE` back to the object store and is documented as an exception. The re-run **passed**:
* backup 12.4 s;
* restore and validation 26.2 s;
* 34/34 tables and 285,764 rows matching;
* 13/13 objects with 0 checksum mismatches;
* synthetic sign-in HTTP 200 with 3 readings.

**Third drill (2026-11-18).** The `DAC_OVERRIDE` stop-gap was then replaced: the object store runs as uid 1000
with no capabilities, after a one-time `chown` of the dev volume (13/13 backed-up objects verified intact). The
drill passed on fresh volumes:
* backup 4.3 s;
* restore and validation 27.0 s;
* 34/34 tables and 306,421 rows matching;
* 14/14 objects with 0 checksum mismatches;
* synthetic sign-in HTTP 200 with 3 readings.

**Encrypted drill (2026-11-18, `drill.py --encrypted`)**, with the scoped storage identities and the storage-init
job also exercised in the restore environment. It **passed**:
* restore and validation 29.2 s;
* 34/34 tables and 327,218 rows matching;
* 15/15 objects with 0 checksum mismatches;
* synthetic sign-in HTTP 200 with 3 readings.

Encryption checks, all true:
* the archive starts with the age header;
* the plaintext folder was removed;
* no plaintext markers (`PGDMP`, `manifest.json`) appear in the archive;
* the **separate recovery key decrypts**;
* a wrong key is rejected;
* a tampered archive (one flipped byte) is rejected.

The ephemeral keys, the test archive and the temporary decrypted copy were removed afterwards (checked).

A later plaintext drill passed too: 348,026 rows, 16/16 objects, sign-in OK.

The drill caught a defect that would have broken every new installation. That is why it must be repeated after
infrastructure changes.

These numbers hold only for about 10 MB of data on one workstation. Restore time grows roughly with database size,
and the HNSW vector index is rebuilt during `pg_restore`. A larger dataset must be drilled again before any
production RTO figure is quoted.

## RTO / RPO targets

These are **targets**, not guarantees. Only the drill above has been measured.

| | Target | Basis | Status |
|---|---|---|---|
| **RPO** (data loss) | ≤ 24 h | One scheduled `backup.py` per day. There is no WAL archiving, so writes since the last backup are lost. | Achievable once the schedule below is configured. **Not configured** on any host yet. |
| **RTO** (time to service) | ≤ 2 h | Restore to a fresh host with the same images, validate, cut over. The measured restore of about 25 s leaves room for provisioning, decisions and DNS/TLS. | Restore step measured. A full host rebuild and cut-over has **not** been timed. |

To reduce the RPO below 24 h, configure PostgreSQL WAL archiving or a managed database with point-in-time recovery.
That is not implemented in Phase 9.

## Scheduling and monitoring

* **Schedule** (operator action, not done automatically). Linux cron example:
  `15 2 * * * cd /opt/healthmax && python3 scripts/backup/backup.py --encrypt --keep 14 && python3 scripts/backup/offsite.py --latest --config infrastructure/backup/backup-offsite.env`.
  Use Windows Task Scheduler with the same command on Windows hosts.
* Each run writes `backups/metrics/healthmax_backup.prom` with these metrics:
  * `healthmax_backup_last_success_timestamp_seconds`
  * `healthmax_backup_last_run_success`
  * `healthmax_backup_last_size_bytes`
  * `healthmax_backup_last_duration_seconds`
  * `healthmax_backup_last_failure_timestamp_seconds`
* The monitoring stack reads that file through the node-exporter textfile collector. The alerts
  `HealthMaxBackupMissing` (no success for over 26 h) and `HealthMaxBackupFailed` fire from it; see
  docs/phase9-observability.md.
* A failed run renames its folder to `<name>.FAILED`, so it can never be mistaken for a usable backup.
* Retention (`--keep N`) deletes only complete backups made by this tool, oldest first.

## Encryption (age)

* **Tool:** age 1.3.2 (X25519), in a pinned tools image (`infrastructure/docker/backup-tools.Dockerfile`, Alpine
  3.24.4 by digest). It runs with `--network none`, read-only, as `nobody`. Trivy found no HIGH or CRITICAL issues;
  an SBOM is in `security-reports/phase9/`. The host needs no extra software.
* **What `backup.py --encrypt` does:**
  1. Streams the complete backup folder (dump, objects, manifest) as a tar archive into age, so no extra plaintext
     file is written.
  2. Writes `<name>.tar.age` plus `<name>.tar.age.json`. The record holds the sha256, size, the recipients' **public**
     keys, and table and object counts. It contains no health data.
  3. Deletes the plaintext folder unless `--keep-plaintext` is given.
* **Recipients:** at least **two distinct** public keys (the primary recovery key and the separate recovery copy), so
  losing one private key does not lose the backups. `backup.py` refuses a recipients file with fewer than two keys,
  invalid keys, or **any private key**.
* **The backup host can encrypt but never decrypt**: it holds public keys only.
* **Restore of an archive** (`restore.py <name>.tar.age --identity <private key file>`):
  1. Checks the archive's sha256 against its record.
  2. Decrypts in a network-less container; the private key is mounted read-only and never copied.
  3. Extracts with tar's `data` filter (no absolute paths, no links outside the folder).
  4. Restores as usual.
  5. **Always deletes the decrypted temporary copy**, also on failure.

### Encryption keys: generation, custody, rotation, recovery

| Step | Procedure |
|---|---|
| Generate | On an **offline** machine (no network, full-disk encryption) run `age-keygen -o primary.key` and `age-keygen -o recovery.key`. Each prints its public key (`age1…`). |
| Custody | `primary.key`: encrypted removable medium in a safe, custodian A. `recovery.key`: a second medium in a **different location**, custodian B (or a sealed escrow). Neither private key is stored on the backup host, the application host, in the repository, in CI or in the secret manager used by the application. Record custodians and locations in the operations log. |
| Configure | Put only the two `age1…` lines into the recipients file (template: `infrastructure/backup/age-recipients.example`) on the backup host and set `BACKUP_AGE_RECIPIENTS_FILE`. |
| Verify | On the recovery machine, with the real keys: `drill.py --encrypted` uses test keys, so the **real** check is `restore.py <archive> --identity primary.key` **and** `--identity recovery.key`, quarterly and after every key change. |
| Rotate (planned, e.g. yearly or on custodian change) | Generate a new pair offline, add the new public key to the recipients file (temporarily three recipients), and verify a new archive decrypts with the new key. Then remove the old public key. Keep the **old private key** until every archive encrypted to it has expired from local and off-host retention. Only then destroy it (shred the medium) and record that. |
| Rotate (compromise of a private key) | Remove that public key immediately and generate a replacement offline. Archives already encrypted to the compromised key remain readable by whoever holds it: delete them where retention allows. Where object lock forbids deletion, treat them as exposed and document the incident. Re-run a backup and the off-host copy at once. |
| Recover | On the recovery host: Docker plus this repository, then insert the medium and run `restore.py <archive> --identity <medium>/primary.key --project healthmax-recovery`. If the primary medium is lost or damaged, use `recovery.key` (that path is tested in the encrypted drill). |

### Two-custodian key lifecycle (Phase 9.2)

Operational age keys are created, held and used **only** by two named custodians, on offline equipment. No AI
agent, CI system, application host or backup host ever holds a private key.

| Role | Holds | May | May not |
|---|---|---|---|
| Custodian A (primary) | `primary.key` on encrypted removable medium A (safe, site 1) | Decrypt for restores and drills; take part in rotation | Hold B's medium; copy the key to any networked device |
| Custodian B (recovery) | `recovery.key` on encrypted removable medium B (separate site or sealed escrow) | Decrypt when A or medium A is unavailable; take part in rotation | Hold A's medium |
| Backup operator | The two **public** keys only (`BACKUP_AGE_RECIPIENTS_FILE`) | Run `backup.py --encrypt` and `offsite.py` | See or handle any private key |
| Security owner | Records only | Approve ceremonies and rotations; witness | Hold keys |

**Key ceremony (initial generation and every rotation)**
1. An offline machine with full-disk encryption: no network interface enabled, a freshly verified age release
   (checksum checked against the official release).
2. Custodian A runs `age-keygen -o primary.key` and writes it to medium A. Custodian B does the same for
   `recovery.key` on medium B. Each custodian reads out their public line (`age1…`), and the witness records both.
3. Media are labelled with the key ID (the first 12 characters of the public key) and the date, sealed, and stored
   at the two sites. The offline machine's working copies are shredded.
4. The backup operator receives **only** the two public lines through the change process. The operator installs
   them as the recipients file, and the preflight must show "2 distinct public recipients, no private key".
5. **Acceptance test:** a fresh `backup.py --encrypt` archive is decrypted on the recovery machine **with each key
   separately** (`restore.py <archive> --identity …/primary.key` and `--identity …/recovery.key`). Both must pass
   before the ceremony is closed.
6. The record holds date, custodians, witness, key IDs, media locations and acceptance results. It never holds key
   material.

**Ongoing**
* **Quarterly:** a real-key restore drill alternating between the custodians, and an inventory of both media.
* **Planned rotation** (yearly, or on custodian change): run the ceremony for a new pair. There are temporarily
  more than two recipients. Remove the old public keys, but keep the old private media until every archive
  encrypted to them has passed local and off-host retention, then destroy the media with a witness.
* **Compromise or loss of one key:** follow the compromise row in the table above. While one key is lost, every
  backup still decrypts with the other. Start a rotation **within 24 h** so two keys are restored.
* **Loss of both keys** makes all archives encrypted to them unrecoverable. This is why two sites and two
  custodians are mandatory.

### Test-only key exception (approved; Phase 9.1 and 9.2)

Automated tests need private keys to prove that wrong keys and tampering are rejected. Allowed:
* `drill.py --encrypted` generates **two disposable age key pairs** in a `--network none` container;
* `scripts/deployment/test_image_signing.py` generates a **disposable cosign test key pair** the same way.

Both are used only on synthetic data or test images, never exported or reused, and destroyed at the end of the run
(the scripts check and report it). These keys are not operational keys, cannot decrypt any real backup and cannot
sign any deployable image. Operational keys exist only through the ceremony above.

## Off-host copies

`scripts/backup/offsite.py` uploads **only** age archives, using a **separate** S3-compatible account. It refuses,
with a clear message and without uploading anything, when any of these hold:

| Condition | Verified |
|---|---|
| The destination is not configured (`BACKUP_S3_BUCKET`, `_ACCESS_KEY_ID`, `_SECRET_ACCESS_KEY` missing) | Refusal test |
| The credentials are the application's (`S3_ACCESS_KEY_ID`/secret or `S3_ADMIN_*`) | Refusal tests (key and secret) |
| The endpoint is the application's own object store (`objectstore`, localhost) | Refusal test |
| The file is not age-encrypted, has the wrong extension, or does not match the sha256 in its record | Refusal tests |
| Bucket versioning is not Enabled | Test store: refused (exit 3) |
| Object lock is not Enabled, or there is no retention (neither a bucket default nor `BACKUP_S3_RETENTION_DAYS`) | Test store: refused (exit 3) |

On a locked, versioned test bucket:
* the synthetic archive uploaded with COMPLIANCE retention;
* it was **re-downloaded and its sha256 verified**;
* deleting the stored version was **refused (`AccessDenied`)**, and an overwrite only added a new version.

A success writes `healthmax_backup_offsite_last_success_timestamp_seconds`; the alert `HealthMaxOffsiteBackupStale`
fires once copies are configured and stop. The test run's metric was removed again from the real metrics file.

**Operator configuration (not done; no destination or credentials were provided):**
1. Create a bucket at a different provider or account with **object lock enabled at creation** (this also enables
   versioning) and a default retention, e.g. COMPLIANCE for 35 days.
2. Create a backup-only identity with, where the provider supports it, PutObject, GetObject, List and
   Get-Lock/Versioning, and **no DeleteObject**.
3. Fill `infrastructure/backup/backup-offsite.env` (from the `.example`; git-ignored, mode 600).
4. Schedule `backup.py --encrypt` and then `offsite.py --latest` daily.

## Remaining gaps

| Gap | Risk | Required before production |
|---|---|---|
| Real age key pairs not generated; recipients file not configured on any host | Encrypted backups cannot be produced in production yet | Operator: generate keys offline, configure recipients, run the real-key restore check |
| Off-host destination not configured | Losing the host loses the data and the local backups | Operator: provide the bucket, account and credentials (see above) |
| Local `backups/` folder on an unencrypted disk (plaintext only transiently with `--encrypt`) | Exposure during the backup run | Encrypted volume for the host (P7-13) |
| No point-in-time recovery | RPO is limited by the backup interval | WAL archiving (e.g. pgBackRest/wal-g) or a managed PostgreSQL with PITR |
| Restore drills are manual | The procedure can rot | Run `drill.py --encrypted` monthly and after every schema migration; quarterly real-key restore |

## Production recovery (cut-over) procedure

`restore.py` deliberately stops at a validated **isolated** environment. To recover production:

1. Declare the incident. Stop writes: put the proxy in maintenance mode, or stop `backend` and `frontend`.
2. Pick the backup. Record its name, manifest checksum and age (this is the realised RPO).
3. Restore into an isolated project on the recovery host:
   `python scripts/restore/restore.py <backup> --project healthmax-recovery`.
4. Review `restore-report.json`: row counts, objects, readiness. Sign in with a known synthetic test account (`--check-login`).
5. Cut over **by configuration, not by copying data over the old database**, using one of these:
   * point the reverse proxy at the recovered project's backend;
   * rename the projects during a maintenance window and start the recovered stack with published ports.

   Keep the old volumes until the incident review is done. Do not delete them during recovery.
6. Rotate the secrets that may have been exposed (docs/phase9-deployment-guide.md, "Rotation").
7. Record the timings (realised RTO) and lessons in the incident review.
