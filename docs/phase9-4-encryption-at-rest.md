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

## Status

| Item | Status |
|---|---|
| Backup encryption | PASS (verified locally) |
| PostgreSQL, documents, volumes, host disk, logs | **BLOCKED** (S13) |
| Temporary files in containers | PASS (tmpfs, read-only roots); host swap **BLOCKED** |
