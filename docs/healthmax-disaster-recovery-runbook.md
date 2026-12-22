# HealthMax — Disaster-recovery runbook

Detailed procedure and safety rules: docs/phase9-backup-restore.md. Exact operational steps:
docs/phase9-3-staging-readiness.md section 5. Status 2026-11-23: mechanism verified locally with **ephemeral test
keys**. **Never exercised with operational keys, an off-host copy or a second host** (S2–S5).

## Scope

| Data | Recovered from |
|---|---|
| PostgreSQL (all application data) | Encrypted backup `<name>.tar.age`, containing a `pg_dump` and its manifest |
| Uploaded documents | The same archive (object copy with per-object sha256) |
| Database roles and passwords | Recreated from the secret store (`roles.sql`), never from backups |
| Redis | Not backed up (cache, rate limits, pub/sub) |
| Models | Shipped in the image, checksum-verified |

## Recovery (recovery machine, not the backup host)

1. Download the archive from the off-host bucket with a read-only identity, then compare its sha256 with the `.json`
   record.
2. Get the **primary** key from offline media. If that custodian is unavailable, use the **recovery** key.
3. Restore into an isolated project:
   `python scripts/restore/restore.py <archive>.tar.age --identity <media>/primary.key --project healthmax-recovery --confirm <name>`.
4. The restore refuses:
   * the live project;
   * a wrong confirmation;
   * reuse of an existing environment without `--replace`;
   * a tampered archive or dump.
5. It validates:
   * row counts per table;
   * the Alembic revision;
   * every object's sha256;
   * API readiness as the least-privilege role.
6. Promote only after validation: stop the damaged environment, point the deployment at the restored volumes (or
   restore into it with `--replace` after a final backup), then run smoke tests.
7. Remove temporary decrypted material; the scripts do this automatically, then verify. Record the date, people,
   archive, duration and result.

## Targets (proposed, not yet agreed)

* RPO 24 h (daily backup).
* RTO: restore and validate in about 35 s locally for the current data volume. Real figures must be measured on
  staging.

## Never

* Restore into the live project.
* Put a private key on a networked host.
* Upload a plaintext backup.
* Delete backups or evidence without the owner's written decision.
