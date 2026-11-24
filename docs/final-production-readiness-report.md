# HealthMax — Final production-readiness assessment (Phase 15)

Date: 2026-11-23. Assessed against the repository at `2ce8bbb` plus the uncommitted Phase 10 fixes, and the local
evidence in docs/phase9-3-test-results.md, docs/phase9-integration-git-report.md and docs/phase9-staging-verification-report.md.

Statuses:
* **PASS:** verified with evidence.
* **FAIL:** verified to be missing or failing.
* **BLOCKED:** an external dependency or approval is missing.
* **ACCEPTED RISK:** explicitly approved by the responsible authority. No risk has been accepted by such an
  authority, so none is listed.

## Conclusion

# NOT READY FOR PRODUCTION

HealthMax must not process real patient data. Mandatory items are BLOCKED (independent, clinical, privacy,
infrastructure) or FAIL (account recovery and verification, multi-replica recovery). Staging has never been
deployed.

## Requirements

| # | Requirement | Status | Evidence / reason |
|---|---|---|---|
| 1 | Production infrastructure (hosts, managed or encrypted storage, DNS, firewall) | **BLOCKED** | No host provisioned (S11); docs/phase9-production-architecture.md describes the target only |
| 2 | TLS | **BLOCKED** | Proxy verified locally (`internal` mode, 19/19); a real certificate (`acme`) needs DNS |
| 3 | Encryption at rest | **BLOCKED** | Only backups are encrypted (S13, docs/phase9-4-encryption-at-rest.md) |
| 4 | Least-privilege database roles | **PASS** (local) | Separate owner and runtime roles, non-superuser API (Phase 9); not yet verified on a deployed host |
| 5 | Secret management | **BLOCKED** | Rules in place (startup validation, preflight, no reuse across environments); no secret manager or env file configured |
| 6 | Independent penetration test | **BLOCKED** | Not commissioned (14.1) |
| 7 | Clinical safety review | **BLOCKED** | Not performed (14.2); the fall model is synthetic-only |
| 8 | Privacy and regulatory assessment | **BLOCKED** | Not performed (14.5); no compliance is claimed |
| 9 | Backup and restore | **BLOCKED** | Mechanism PASS locally (encrypted drill, refusals 8/8 and 7/7); no operational keys or off-host destination (S2–S5) |
| 10 | Disaster recovery | **BLOCKED** | Procedure documented (docs/healthmax-disaster-recovery-runbook.md); never exercised with real keys or a second host |
| 11 | Multi-replica recovery | **FAIL** | Not designed: startup recovery assumes one backend process (P7-23); capacity about 10 active users per process (P7-19) |
| 12 | Monitoring and alerting | **BLOCKED** | Rules and tests PASS (18 rules), Grafana 18/18 locally; real e-mail delivery untested (S7, S8) |
| 13 | Incident response | **BLOCKED** | Runbooks exist (docs/phase9-observability.md, operations runbook); no on-call owner or exercised process |
| 14 | E-mail verification and password recovery | **FAIL** | Not implemented (P7-10) |
| 15 | CI/CD security | **BLOCKED** | Workflows pinned, least privilege, fail-closed (actionlint clean); ~~CI has never run on GitHub~~ **2026-11-24:** CI ran on GitHub for PR #1 (run 45361382801, `a8b0d8f`, all 5 jobs green; 2 end-to-end tests passed only on retry, pr1-ci-failure-analysis.md §7). Still BLOCKED: deploy workflows never run; `main` has no enforceable branch protection on the current plan |
| 16 | Image signing and provenance | **BLOCKED** | Local tests 13/13 and 48/48; **2026-11-24:** 14/14 on the GitHub Linux runner (key-privacy check added); keyless path unproven (S14) |
| 17 | Vulnerability management | **BLOCKED** | Weekly re-scan with the OSV cross-check (fixed in Phase 10); open exceptions E2–E4, E6–E11, E13, E14 without an accepting authority; **E10 decision required** (Internet-facing proxy HIGH) |
| 18 | Human-reviewed RAG and agent evaluations | **BLOCKED** | 30 RAG and 92 agent cases are developer-labelled drafts (14.4) |
| 19 | ML validation | **BLOCKED** | Activity model: public-dataset results only; fall model: synthetic only; UP-Fall incomplete (14.3) |
| 20 | Support and maintenance ownership | **BLOCKED** | No named owners for operations, security or clinical safety |
| 21 | Operational documentation | **PASS** | Deployment, operations, DR runbooks; backup, observability and GitHub-environment guides |
| 22 | Staging acceptance | **BLOCKED** | Staging never deployed (Phase 12) |

Counts: PASS 2, FAIL 2, BLOCKED 18, ACCEPTED RISK 0.

## What would change the conclusion

All FAIL items fixed and re-tested; every BLOCKED item closed with evidence by its owner (the tracker lists each);
risk acceptances signed by the responsible authority; a staging acceptance report; then a new assessment.
