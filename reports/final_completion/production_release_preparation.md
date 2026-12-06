# HealthMax - Production release preparation (Phase 16), 2026-11-26

**Production status: BLOCKED. 0 of 19 mandatory preconditions are met.** Nothing may be deployed to production, no
real patient data migrated and no clinical use enabled until every precondition passes and the owner signs §5.

## 1. Material index

| Required material | Location | State |
|---|---|---|
| Production deployment checklist (19 preconditions) | `docs/production-release-checklist.md` | Ready; 0/19 met |
| Deployment runbook | `docs/healthmax-deployment-runbook.md` | Ready; never run on a host |
| Rollback runbook | `docs/healthmax-deployment-runbook.md#rollback` | Ready; not rehearsed (precondition 16) |
| Incident response runbook | `docs/healthmax-incident-response.md` | Ready; roles unassigned |
| Backup and disaster recovery | `docs/phase9-backup-restore.md`, `docs/healthmax-disaster-recovery-runbook.md` | Local drills only |
| Monitoring and alert runbooks | `docs/phase9-observability.md` (incl. new object-store section) | Rules unit-tested; delivery never tested |
| Production architecture | `docs/phase9-production-architecture.md` | Not approved by an independent reviewer |
| Production env template | `infrastructure/env/production.env.example` | Placeholders only |
| Release notes (draft) | §2 below | Draft |
| Monitoring dashboard checklist | §3 below | Ready |
| On-call and escalation | §4 below | Template; no names |
| Release sign-off | §5 below | Unsigned |

## 2. Release notes (draft for the first release from `main` after PR #1)

Changes on `phase9-integration` since `main` (`7e31e75`), plus uncommitted work of 2026-11-26:

* Redesigned UI and anatomical 3D body explorer with a no-WebGL fallback and light mode for software rendering.
* Live stream reliability over Redis (access changes and revocations applied before later events; fail-closed resync).
* Account e-mail: verification (mandatory in staging/production), password reset, **e-mail change** (re-authentication,
  link to the new address, sessions revoked, notice to the old address).
* Rate limiting: sliding window shared across replicas; per-address limits for e-mail requests.
* Multi-replica foundations: work leases with takeover, shared LLM semaphore, race-safe registration.
* Supply chain: hash-pinned Python dependencies (backend, ML image, ML CI); SeaweedFS 4.55; cosign 3.1.5.
* Operations: object-store capacity check, configurable volume budget, three new alerts and dashboard panels.
* ML provenance: synthetic fall dataset version recorded.
* Migrations `0009`-`0011` (additive; previous release runs on the new schema).
* **Known limitations:** see `docs/healthmax-known-limitations.md` and the readiness assessment; synthetic-only fall
  model; no independent review; E10 open.

## 3. Monitoring dashboard checklist (before go-live)

- [ ] Prometheus scrapes `healthmax-api` (bearer token), `node`, `prometheus`; all targets up.
- [ ] Rules loaded: 9 groups incl. `healthmax-objectstore` (verified locally 2026-11-26 after a Prometheus restart).
- [ ] Grafana "HealthMax Operations": API up, dependencies, backup age, disk free, document storage left, volume
      slots free, capacity-check age, latency, errors, DB pool, queues, agents, LLM, RAG, ML panels show data.
- [ ] Textfile metrics present: `healthmax_backup.prom`, `healthmax_objectstore.prom` (scheduled jobs running).
- [ ] Alertmanager delivers a **test alert** to the on-call address and the resolve message arrives (precondition 15).
- [ ] Log shipping/retention configured; no secrets or health data in logs (spot check).

## 4. On-call and escalation (template - names required, precondition 15)

| Role | Person | Contact | Backup |
|---|---|---|---|
| Incident lead | _(owner to name)_ | | |
| Operator (infrastructure) | | | |
| Security reviewer | | | |
| Privacy contact (breach assessment, notifications) | | | |
| Clinical safety contact | | | |

Escalation: critical alert -> operator within 15 min -> incident lead if not resolved in 30 min or any data-exposure
suspicion -> privacy contact for breach assessment (statutory notification timelines per V-05 advice) -> owner.
Severity definitions and playbooks: `docs/healthmax-incident-response.md`.

## 5. Release sign-off (all required; unsigned)

| Gate | Evidence reference | Signed by | Date |
|---|---|---|---|
| CI green on the exact release SHA on `main` | | | |
| Staging acceptance from the same SHA | | | |
| Penetration test + retest (V-01) | | | |
| Clinical safety approval (V-02) or features disabled | | | |
| ML validation (V-03) or fall/anomaly features disabled | | | |
| RAG/agent blind review (V-04) | | | |
| Privacy and legal assessment (V-05) | | | |
| Residual risks resolved or accepted with expiry (incl. E10) | | | |
| Encryption at rest, TLS, backups/off-host/key ceremony verified | | | |
| Monitoring, alert delivery, on-call named | | | |
| Rollback and incident rehearsal | | | |
| Load test at expected audience | | | |
| User-facing documents published | | | |
| **Owner: explicit production release approval** | | | |
