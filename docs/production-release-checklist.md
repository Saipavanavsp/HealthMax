# Production release checklist (Phase 16 gate)

Prepared 2026-11-25. **Not executed. Production deployment is prohibited until every line below is ticked with
evidence and the owner signs section 4.** A line may be ticked only by the named role; "N/A" needs a written reason
signed by the owner.

## 1. Preconditions

| # | Requirement | Evidence required | Role | Done |
|---|---|---|---|---|
| 1 | Release commit on `main`, merged through a reviewed PR, with **every CI job green** on that exact SHA | CI run URL + SHA | Owner | [ ] |
| 2 | Branch protection / required checks on `main` (PR1-04) | Settings screenshot or export | Repository admin | [ ] |
| 3 | Staging deployed from the same SHA and accepted | `docs/staging-acceptance-report.md` (does not exist yet) | Owner + QA | [ ] |
| 4 | Backup and restore drills on staging: encrypted backup, off-host copy with object lock, restore with **each** key separately, delete refused | Drill records in `docs/phase9-backup-restore.md` | Operator + custodians | [ ] |
| 5 | Independent penetration test and retest; no open critical/high findings without an accepted risk | Tester's report and retest | External tester | [ ] |
| 6 | Clinical safety review: hazard log, safety case, required changes done | Clinical report | Clinical reviewers | [ ] |
| 7 | Independent ML validation (UP-Fall complete, cross-dataset, calibration, subgroups) or the fall/anomaly features disabled for release | ML report, or a configuration record | ML reviewer / owner | [ ] |
| 8 | Human review of the 30 RAG and 92 agent cases (plus adversarial additions); labels no longer draft | Reviewer names and dates in the case files; agreement report | Independent reviewers | [ ] |
| 9 | Privacy and regulatory assessment for the target jurisdiction (DPIA, device classification, lawful basis, retention) | Professional's written assessment | Privacy / regulatory professionals | [ ] |
| 10 | Every residual risk resolved or **explicitly accepted** by the owner with an expiry - including E10 | Signed register entries; [decisions/E10-proxy-go-jose-decision-record.md](decisions/E10-proxy-go-jose-decision-record.md) | Owner + security | [ ] |
| 11 | Production secrets generated for production only, in the secret manager; preflight shows no reuse | `preflight.py --environment production`: 0 FAIL, 0 BLOCKED | Operator | [ ] |
| 12 | Key ceremony: two age recipients for production backups; custody record | Ceremony record | Custodians | [ ] |
| 13 | TLS verified (public CA, HSTS, redirect) and encryption at rest verified for every data volume | Smoke-test output; encryption evidence reviewed | Operator + security | [ ] |
| 14 | Account e-mail provider live; verification and reset delivered to an approved test address | Delivery record with TLS headers | Operator | [ ] |
| 15 | Monitoring and alerting: test alert delivered and resolved; on-call rota named | Alert record; rota | Operator | [ ] |
| 16 | Incident response and rollback rehearsed: previous SHA redeploy and schema restore into an isolated project | Rehearsal record | Operator | [ ] |
| 17 | Fresh full-severity image scan of the exact production digests; no fixable HIGH/CRITICAL in HealthMax images | Scan report | Platform engineer | [ ] |
| 18 | Capacity: load test at the expected audience size (single replica ~10 active users today; replicas need [multi-replica.md](multi-replica.md) items) | Load-test report | Platform engineer | [ ] |
| 19 | User-facing documentation: intended use, limitations, privacy notice, terms, support contact | Published pages | Owner | [ ] |

## 2. Release execution (only after section 1 is complete)

1. Run `deploy-production.yml` with the release SHA and the typed confirmation; two production reviewers approve.
2. The workflow verifies signatures, SBOM and provenance before contacting the host, takes an encrypted backup,
   migrates, waits for health, and runs the smoke test (`/`, `/login`, internal endpoints 404, HSTS).
3. Watch dashboards and alerts for at least one hour; keep the previous SHA ready for rollback.

## 3. Rollback triggers (decide before releasing)

* Smoke test failure, `/readyz` failing for more than 5 minutes, error rate or latency alerts, any data-exposure
  suspicion, any safety-agent failure in production logs -> redeploy the previous SHA; restore data only from the
  pre-deploy backup into an isolated project first.

## 4. Owner authorisation

| Field | Value |
|---|---|
| Release SHA | |
| All section 1 items complete (yes/no) | |
| Residual risks accepted (list, with expiry) | |
| Authorised by (owner) | name, date |
| Witness (security reviewer) | name, date |
