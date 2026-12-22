# Phase 9.4 — Staging deployment report (Stages 8 and 9)

Date: 2026-11-23. **No staging deployment was performed.** Stage 9 requires explicit approval and an environment
that does not exist yet. The workflow review (Stage 8) was done locally.

## 1. Pre-deployment summary (as it stands today)

| Field | Value |
|---|---|
| Target environment | staging |
| Target hostname | **unknown**: `PUBLIC_HOSTNAME` not supplied (S1, S11) |
| Repository | the GitHub `origin` of this checkout |
| Commit SHA | **none eligible.** HEAD `7e31e75` predates all Phase 9–9.4 work, which is uncommitted (S0). A deployable SHA exists only after an approved commit, a push and green CI |
| Image digests | **none.** Images are built, scanned, pushed, signed and attested by the workflow itself; no run has happened |
| Database target | **unknown**: staging PostgreSQL on the staging host (or managed), not provisioned |
| Migration plan | Alembic head `0008` (single head, verified by the preflight); upgrade-only; runs as `healthmax_owner` after an **encrypted** backup |
| Backup status | **BLOCKED**: no recipients or destination; the workflow stops before migrations without `BACKUP_AGE_RECIPIENTS_FILE` |
| TLS status | **BLOCKED**: no DNS or certificate. The proxy is verified locally in `internal` mode (19/19) |
| Rollback strategy | Re-run "Deploy to staging" with the previous good SHA (immutable, signed digests). Schema rollback only by restoring the pre-deploy encrypted backup into an isolated project, then promoting it |
| Outstanding warnings | `GRAFANA_ADMIN_PASSWORD` unset; E10 (proxy go-jose HIGH, no fix); P93-02 (scanner under-reporting); open-store root cause unproven |

**Decision: not deployable. Approval was not requested,** because the prerequisites (S0–S14) are missing. Nothing
was started.

## 2. Workflow review (Stage 8), verified locally

| Requirement | Result | Evidence |
|---|---|---|
| Signed image provenance | PASS (local) | SLSA v1 attestation required; 13/13 isolated-registry tests |
| Correct commit identity | PASS (local) | `--expect-commit "$SHA"`: provenance must name the deployed commit (refusal tested) |
| Correct repository, workflow and branch identity | PASS (pattern level) | `^https://github\.com/<repo>/\.github/workflows/deploy-reusable\.yml@refs/heads/main$`; 22 hostile identities refused (48/48 unit test) |
| Image digest verification | PASS (local) | Digest-only references; signature payload and attestation subjects must equal the digest |
| No unsigned image deployment | PASS (local) | Unsigned, untrusted-key and mismatched-digest images refused |
| Fail closed before host contact | PASS (static) | Step order: preflight → checkout → cosign → verify → SSH (asserted by test) |
| Host key verification | PASS (static) | `StrictHostKeyChecking=yes`, `BatchMode=yes`, `known_hosts` from the `DEPLOY_KNOWN_HOSTS` secret |
| Least-privilege permissions | PASS (static) | Default `contents: read`; build job `packages: write` + `id-token: write`; deploy job `contents: read` + `packages: read` (cannot sign) |
| Staging environment protection | BLOCKED | Needs the GitHub `staging` environment with deployment branch `main` (S9) |
| Production separation | PASS (static); BLOCKED (configuration) | See docs/phase9-4-production-separation.md |
| Deployment approval | BLOCKED | Production required reviewers (S10). Staging is manual dispatch only |
| Rollback | Documented; NOT TESTED | Needs two real deployments |
| Secret handling | PASS (static) | Secrets only via `env:`; the preflight passes booleans; deploy key written with `umask 077` and removed in an `always()` step; no PAT anywhere; GHCR uses `GITHUB_TOKEN` |
| Keyless signing on GitHub | BLOCKED (S14) | Needs a real run (Fulcio/Rekor) |

## 3. Stage 9 steps

| # | Step | Status |
|---|---|---|
| 1–20 | Verify signature, commit, host, secrets, database, backup and TLS; migrate; deploy; readiness; smoke tests; connectivity; authentication; four roles; store restrictions; Grafana and Prometheus; alerts; documents; AI degradation; rollback | **NOT TESTED**: no approved environment or commit. Local equivalents are in docs/phase9-3-test-results.md and docs/phase9-4-post-deployment-validation.md |

No production deployment occurred. No GitHub environment, secret or variable was created or changed.
