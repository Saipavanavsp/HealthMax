# Phase 9.4 — Encryption at rest (Stage 5)

Date: 2026-11-23. Status: **BLOCKED (S13).** No staging host or provider exists, so no infrastructure encryption
can be verified. This document states what is and is not encrypted today, and what must be shown before the item
passes.

HealthMax does **not** encrypt the live database or uploaded documents at the application level.
* Passwords are Argon2id **hashes**. Hashing is not encryption.
* Backups are age-encrypted, but that protects backup copies only, not the running data.

Infrastructure-level encryption is therefore **required**. Nothing in the application substitutes for it.

## Inventory

| Data at rest | Where it lives | Encrypted today (local dev) | Required for staging | Status |
|---|---|---|---|---|
| PostgreSQL data (all health data, documents' text and embeddings, audit log, password hashes) | Docker volume `pgdata` on the host disk | No (local disk, synthetic data) | Encrypted volume or disk (LUKS/dm-crypt, or provider block-storage encryption), or a managed PostgreSQL with storage encryption | **BLOCKED** |
| Database backups | `backups/<name>.tar.age` on the host, then off-host | **Yes**: age, two public recipients; plaintext removed after encryption (drill verified 2026-11-23) | The same, plus object lock off-host | PASS (mechanism); off-host **BLOCKED** (S3–S5) |
| Uploaded documents (PDF originals) | SeaweedFS volume `objectdata` | No | Encrypted volume or disk, or managed S3 with `S3_SERVER_SIDE_ENCRYPTION=AES256` or `aws:kms` (supported by the app) | **BLOCKED** |
| Other persistent volumes: `promdata`, `alertdata`, `grafanadata`, `caddydata` (TLS private key) | Host disk | No | Encrypted disk (operational data, plus the TLS key) | **BLOCKED** |
| Deployment-host disk (OS, Docker root, env file with secrets) | Host | n/a | Full-disk or data-disk encryption; env file mode 600 | **BLOCKED** |
| Logs (Docker json-file, rotated) | Host disk under the Docker root | No | Encrypted disk; logs carry no secrets or identifiers (verified locally) | **BLOCKED** (disk) |
| Temporary files | Containers: `/tmp` is **tmpfs** (RAM) for the API, store and proxy; root filesystems read-only. Restore and decrypt temp copies are removed after use (verified) | RAM only | Swap disabled or encrypted (tmpfs pages can be swapped) | **BLOCKED** (host swap) |
| Redis | No persistence of health data (cache, rate limits, pub/sub) | n/a | Encrypted disk if persistence is enabled | n/a |
| Offline key material | Custodians' offline media | Custodian responsibility | Encrypted offline media, two sites | **BLOCKED** (S2) |

## What must be supplied to pass

One of the following, **recorded with evidence** in this document:

1. **Provider block-storage encryption:** the provider's statement or console evidence that the volumes backing the
   Docker root, and any separate data volume, are encrypted (provider-managed or customer-managed keys). Record the
   key-management model.
2. **Host disk encryption (LUKS):** output of `lsblk -o NAME,TYPE,MOUNTPOINT` showing the Docker root on a `crypt`
   device, plus the key-unlock procedure for reboots.
3. **Managed services:** PostgreSQL and S3 with storage encryption enabled; set `S3_SERVER_SIDE_ENCRYPTION`.

`scripts/deployment/host_check.sh` (new, read-only) reports whether the Docker data directory sits on a dm-crypt
device and whether swap is active. It reports **WARNING**, not PASS, when none is found, because provider-level
encryption is invisible from inside the VM. A WARNING must then be closed with the provider's evidence. The script
alone cannot prove provider encryption.

## Key ownership and rotation (P7-13 requirements, added 2026-11-25)

| Key | Protects | Owner | Rotation | Recovery / two-custodian rule |
|---|---|---|---|---|
| Disk / volume key (LUKS) or provider-managed key (KMS) | Database, documents, TLS key, logs on the host | Operator (LUKS) or provider + owner (KMS) | Provider/KMS: yearly or on compromise; LUKS: add a new key slot, then remove the old one | LUKS header backup and unlock passphrase held by two named people in separate locations; KMS: key deletion protection on, two administrators |
| Managed PostgreSQL / S3 storage encryption | Database files and object versions | Provider; owner chooses provider- or customer-managed keys | Provider policy; customer-managed keys yearly | Customer-managed keys: two key administrators, deletion window enabled |
| Backup age keys (two recipients) | Encrypted backups, off-host copies | Two custodians (S2) | New pair if a custodian leaves or a key may be exposed; re-encrypt retained backups or keep the old private key under custody until those backups expire | Either private key alone restores (tested); both stored offline on encrypted media at different sites |
| TLS private key | HTTPS | Caddy (automatic, `caddydata` volume) | Automatic with the certificate | Re-issued automatically; protected by disk encryption |

## What happens when keys are unavailable

* **Disk/volume key missing at boot (LUKS):** the data volume does not mount; Docker starts without data and the API
  health check fails (`/readyz` reports the database). Nothing is served from an empty database by mistake because the
  migrate job and the API need the existing schema. Recovery: unlock with a custodian's passphrase.
* **KMS key disabled or deleted (managed services):** the provider refuses reads; the API returns 503
  (`service_unavailable`) without details. A deleted key within its deletion window can be restored; after it, the
  data is unrecoverable - restore from backup into new encrypted storage.
* **Backup age keys:** backups cannot be decrypted with neither private key; this is why two custodians hold
  independent keys. The deploy workflow refuses to proceed without the recipients file (no unencrypted backups).

## How encryption is verified on staging (S13)

1. Run `scripts/deployment/host_check.sh` on the host and keep its output (dm-crypt device under the Docker data
   directory, swap state).
2. If the provider encrypts block storage or managed services: export the console/API evidence that encryption is on
   for each volume/instance and the key-management model.
3. Record the evidence and date in this document, then set `ENCRYPTION_AT_REST_EVIDENCE` in the staging env file to
   its reference. The preflight then reports **WARNING** (a reviewer confirms), never PASS: provider encryption is
   invisible from inside the VM.
4. Reboot drill: confirm the volume unlocks through the documented procedure and the stack becomes healthy.

## What the application does (and does not) do

* No application-level encryption of live data; adding it (e.g. envelope encryption of documents) would need a KMS
  and is out of scope until the infrastructure is chosen.
* `S3_SERVER_SIDE_ENCRYPTION=AES256|aws:kms` is supported for managed S3; the preflight fails on any other value and
  warns when an external store is configured without it (2026-11-25).
* No encryption key exists in the repository or in this pass; none was generated.

## Status

| Item | Status |
|---|---|
| Backup encryption | PASS (verified locally) |
| PostgreSQL, documents, volumes, host disk, logs | **BLOCKED** (S13) |
| Temporary files in containers | PASS (tmpfs, read-only roots); host swap **BLOCKED** |
| Preflight enforcement (no evidence -> BLOCKED; evidence -> WARNING) | DONE (local, 2026-11-25) |
