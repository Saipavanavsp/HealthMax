# Phase 9.4 — Staging backup validation (Stage 6)

Date: 2026-11-23. Status: **BLOCKED.** None of the external steps was performed. There are no operational age public
keys (S2), no off-host destination or backup-only credentials (S3, S4), no written approval for the external test
(S5), and no staging host (S11). **Nothing was uploaded.** No private key was generated, requested or handled.

## Required steps and their status

| # | Step | Status | Evidence / reason |
|---|---|---|---|
| 1 | Synthetic staging backup | BLOCKED | No staging host |
| 2 | Encrypt to both recipients | BLOCKED | No operational public keys. Mechanism verified locally (below) |
| 3 | Plaintext cleanup | BLOCKED on staging | Verified locally |
| 4 | Upload to the approved destination | BLOCKED | No destination; no approval |
| 5 | Remote object integrity | BLOCKED | `offsite.py` re-downloads and compares the sha256 (verified against a local test store in Phase 9.1/9.2) |
| 6 | Download | BLOCKED | |
| 7 | Checksum verification | BLOCKED on staging | Verified locally |
| 8 | Isolated restore | BLOCKED on staging | Verified locally |
| 9 | Recovery with the recovery identity | BLOCKED | Needs the real recovery custodian; verified locally with ephemeral test keys |
| 10 | Object-lock retention | BLOCKED | Destination must refuse deletion of the protected version (verified on a local test store) |
| 11 | Record results | This document | |

## Local evidence retained (not a substitute for the external test)

**Encrypted drill, 2026-11-23** (`scripts/restore/drill.py --encrypted`, ephemeral test keys in a network-less
container, destroyed afterwards):
* 15.9 MB dump, 34 tables and 450,574 rows, 21 objects;
* age header present; plaintext removed; no plaintext markers;
* the recovery key decrypts; a wrong key and a tampered archive are rejected;
* restored into an isolated project: rows match, 21/21 objects with 0 checksum mismatches, synthetic sign-in 200;
* restore took 33.9 s; all temporary material removed.

Also on 2026-11-23: backup and restore refusals 8/8, and off-host refusals 7/7 (unconfigured destination,
application key, application admin secret, application endpoint, non-encrypted file, wrong extension, checksum
mismatch).

## To unblock

Follow docs/phase9-3-staging-readiness.md section 5 (exact procedure) and docs/phase9-backup-restore.md ("Authorized
external backup workflow"). Prerequisites, all through the approved secret channel:
* the two public keys;
* `backup-offsite.env`;
* the bucket with object lock and retention;
* written approval to contact the destination.
