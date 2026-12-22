# Production readiness checklist

Assessed 2026-11-15 after Phase 7; updated 2026-11-18 after Phase 9.1; **updated 2026-11-23 after Phase 9.4**
(no staging deployment possible yet: [phase9-4-staging-readiness-report.md](phase9-4-staging-readiness-report.md)). **HealthMax AI is not ready for real patients or real health data**, and staging is not deployable yet (external configuration is BLOCKED). It is ready
for local demonstration with synthetic data. "Blocker" means the item must be resolved before any deployment that
handles real health data or real users.

| Item | Status | Evidence | Required action | Blocker |
| --- | --- | --- | --- | --- |
| Independent penetration test | **Not done** | Internal review and automated scans only ([penetration-testing.md](penetration-testing.md)) | Commission a qualified third party; fix and re-test findings | **Yes** |
| Clinical safety review | **Not done** | No clinical validation; decision-support wording and safety rules are developer-written | Clinical safety case and hazard log reviewed by qualified clinicians; regulatory classification (medical-device software or not) | **Yes** |
| Privacy and regulatory assessment | **Not done** | Privacy controls documented ([privacy.md](privacy.md)); no HIPAA, GDPR or other compliance is claimed | Data-protection impact assessment, legal basis, processor agreements (incl. any external LLM), retention policy, jurisdiction-specific review | **Yes** |
| Backup and restore | **Implemented and locally verified; external parts BLOCKED** (Phase 9 / 9.1) | Encrypted (age, two recipients) backup and isolated restore drills passed; off-host upload rules verified against a local test store ([phase9-backup-restore.md](phase9-backup-restore.md)) | Generate real keys offline; provide the off-host destination and backup-only credentials; authorized external test (8 steps in the backup doc); schedule | **Yes** |
| Production infrastructure | **Partly done** | Least-privilege DB and storage identities, TLS proxy, hardened containers, monitoring and alerts, secret validation (Phase 9); still no encryption at rest (P7-13), no managed services, no real host | Encrypted volumes or managed PostgreSQL and object storage; provision staging and production hosts | **Yes** |
| CI execution on GitHub | **Partly done (2026-11-24)** | Workflows pinned, linted (actionlint clean) and preflighted locally. ~~CI has never run on GitHub~~ CI ran for PR #1: run 45361382801 on `a8b0d8f`, all 5 jobs green, 2 end-to-end tests passed only on retry ([pr1-ci-failure-analysis.md](pr1-ci-failure-analysis.md) §7). **2026-11-25:** run 45426299673 (attempt 2) on `6a0a231`: all 5 jobs green, Playwright 18/18, 0 flaky. Deploy workflows never run; no GitHub environments configured; no enforceable branch protection on the current plan ([phase9-1-github-validation.md](phase9-1-github-validation.md)) | Administrator configures environments, secrets, reviewers and hosts; first green CI run | **Yes** |
| E-mail verification | **Implemented, locally tested (2026-11-25); delivery BLOCKED** | P7-10: [email-verification-and-password-reset.md](email-verification-and-password-reset.md); enforced in staging/production by the startup validator | SMTP provider and an approved delivery test (S7) | **Yes** for public sign-up |
| Password reset | **Implemented, locally tested (2026-11-25); delivery BLOCKED** | Hashed single-use tokens, 30-min expiry, atomic redemption, uniform answers, sessions revoked | SMTP provider and an approved delivery test (S7) | **Yes** |
| Urgent-event escalation | **Not implemented by design** | Notifications are in-app only; fall-like events wait for human review | Defined escalation policy and channels, clinically reviewed; until then the product must not be presented as a safety or alarm system | **Yes** for any monitoring use |
| UP-Fall real-world fall validation | **Outstanding** | Fall model trained and evaluated on synthetic data only; UP-Fall download partial (519/561) | Complete the download, train and evaluate on real data with subject-disjoint splits, report separately from synthetic results | **Yes** for any fall-related use |
| Human-reviewed evaluation datasets | **Outstanding** | 30 RAG and 92 agent cases are draft | Independent reviewers check every label; record reviewer and date; re-run the evaluations | **Yes** before quoting evaluation results as validated |
| Multi-replica recovery | **Implemented in code, locally tested (2026-11-25); not verified on infrastructure** | Work leases and takeover (P7-23), shared rate and LLM limits ([multi-replica.md](multi-replica.md)); capacity ~10 active users per process (P7-19) | Load balancer, HA PostgreSQL/Redis, replica load test and fail-over drill on staging | **Yes** for scaled deployment |
| Security exceptions E1–E14 | **Open except E5 and E12** | Fresh scans 2026-11-19 ([phase9-2-security-closure-report.md](phase9-2-security-closure-report.md)); E10 (Internet-facing proxy, 1 HIGH without a fix; decision record prepared) and E13 open. **2026-11-25:** E8 resolved for the backend (hash-pinned locks), E14 resolved (cosign 3.1.5); full-severity re-scan in [image-vulnerability-rescan-2026-11-25.md](image-vulnerability-rescan-2026-11-25.md) | Managed services for E4, re-pin on upstream fixes (weekly re-scan), owner decision on E10 before public exposure | Partly (E4, E10 for production) |
| Alert e-mail delivery | **Implemented, locally verified; real delivery BLOCKED** | TLS, certificate validation, authentication, redaction and operational-only content verified with local SMTP capture ([phase9-1-email-validation.md](phase9-1-email-validation.md)) | Provide the SMTP provider, sender, recipients and credentials; authorized delivery test | **Yes** |
| Staging deployment | **Not done** | Preflight 2026-11-23: 39 PASS, 1 WARNING, 9 BLOCKED, 0 FAIL. Phase 9.4: no deployment, because S0–S14 are blocked; ~~all Phase 9–9.4 work is still uncommitted~~ (**2026-11-24:** committed and pushed to the PR #1 branch, not merged) ([phase9-4-staging-audit.md](phase9-4-staging-audit.md)) | Owner-approved commit and push; resolve S1–S14; deploy through deploy-staging.yml | **Yes** |
| Image signing and provenance | **Implemented, locally verified; keyless path BLOCKED** | Keyless cosign signatures, SBOM and SLSA provenance attestations, fail-closed verification before host contact, digest-only deploys, provenance bound to the deployed commit; local tests 13/13 and 48/48 (Phase 9.3) | First real workflow run on GitHub | **Yes** |
| Encryption at rest | **Not verified** | Backups encrypted (age); live database, documents, volumes and host disk not encrypted by the application ([phase9-4-encryption-at-rest.md](phase9-4-encryption-at-rest.md)) | Provider or LUKS evidence for every data volume and the host disk | **Yes** |
| Open findings P7-13, P7-16 (P7-07 mitigated in Phase 9) | **Open** | [phase9-security-review.md](phase9-security-review.md) | Encryption at rest; record the dataset version | **Yes** (P7-13) |

Already in place (not blockers): authentication and session controls, authorization matrix, consent gating, bound
human approvals, fail-closed safety agent, audit logging without health values, CSP and security headers, container
hardening, pinned dependencies, recovery from single-service restarts, full automated regression.

## Git and CI

Current state: 0 commits, no remote, no author identity; the index is a Phase 1 snapshot and all later work is
unstaged or untracked (`security-reports/stage11/git-state.txt`). Nothing should be committed without the owner's
approval. Steps:

1. **Identity**: `git config user.name "<name>"` and `git config user.email "<address>"` (repository or global).
2. **Review what will be committed**: `git status`; confirm `.env`, `backend/app/security/results/load-tokens.json`,
   `ml/datasets/raw/` and `ml/models/embedding-cache/` stay ignored (`git check-ignore -v <path>`). Decide whether to
   commit `security-reports/` (about 30 MB of scan JSON; the CI does not need it, `.gitleaks.toml` is at the root).
3. **Stage the current working tree**: `git add -A` (this replaces the Phase 1 snapshot in the index with the
   current files, including the lockfiles, migrations 0002–0008 and `.gitleaks.toml`), then `git status` again.
4. **Pre-commit secret scan**: `docker run --rm -v "$PWD:/src:ro" zricethezav/gitleaks:v8.30.1 git /src --staged
   --redact --config /src/.gitleaks.toml` must report no leaks (the stale `conftest.py` finding disappears once the
   current version is staged).
5. **Commit**: `git commit -m "HealthMax AI phases 1-7"`.
6. **Remote and push**: create a private GitHub repository, `git remote add origin <url>`, `git push -u origin main`.
7. **Verify CI**: all four jobs (ML, backend, frontend, Docker + e2e) and both security gates must pass. The e2e job
   runs without an LLM (`LLM_PROVIDER=none`); if an LLM-dependent flow fails there, fix the test expectation or the
   job configuration, never a security control. Record the run URL in [deployment-readiness.md](deployment-readiness.md).
8. **Enable repository protections**: branch protection on `main` with required checks, GitHub secret scanning and
   Dependabot alerts.
