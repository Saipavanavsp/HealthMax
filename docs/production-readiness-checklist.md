# Production readiness checklist

Assessed 2026-11-15 after Phase 7. **HealthMax AI is not ready for real patients or real health data.** It is ready
for local demonstration with synthetic data. "Blocker" means the item must be resolved before any deployment that
handles real health data or real users.

| Item | Status | Evidence | Required action | Blocker |
| --- | --- | --- | --- | --- |
| Independent penetration test | **Not done** | Internal review and automated scans only ([penetration-testing.md](penetration-testing.md)) | Commission a qualified third party; fix and re-test findings | **Yes** |
| Clinical safety review | **Not done** | No clinical validation; decision-support wording and safety rules are developer-written | Clinical safety case and hazard log reviewed by qualified clinicians; regulatory classification (medical-device software or not) | **Yes** |
| Privacy and regulatory assessment | **Not done** | Privacy controls documented ([privacy.md](privacy.md)); no HIPAA, GDPR or other compliance is claimed | Data-protection impact assessment, legal basis, processor agreements (incl. any external LLM), retention policy, jurisdiction-specific review | **Yes** |
| Backup and restore | **Not done** | No backup procedure; restore never tested ([recovery-testing.md](recovery-testing.md)) | Automated encrypted backups of PostgreSQL and object storage; documented and rehearsed restore with a recovery-point and recovery-time objective | **Yes** |
| Production infrastructure | **Not done** | Local Compose only, HTTP, no encryption at rest (P7-11, P7-13), superuser DB role (P7-07) | Managed PostgreSQL with pgvector, TLS everywhere, encrypted storage, least-privilege DB roles, secrets manager, monitoring and alerting, log retention ([deployment.md](deployment.md)) | **Yes** |
| CI execution on GitHub | **Not done** | Workflow exists and was dry-run locally; repository has 0 commits and no remote | First commit, push, green CI run (see below) | **Yes** |
| E-mail verification | **Not implemented** | P7-10 | E-mail delivery and verified addresses | **Yes** for public sign-up |
| Password reset | **Not implemented** | P7-10 | Secure reset flow with expiring single-use tokens | **Yes** |
| Urgent-event escalation | **Not implemented by design** | Notifications are in-app only; fall-like events wait for human review | Defined escalation policy and channels, clinically reviewed; until then the product must not be presented as a safety or alarm system | **Yes** for any monitoring use |
| UP-Fall real-world fall validation | **Outstanding** | Fall model trained and evaluated on synthetic data only; UP-Fall download partial (519/561) | Complete the download, train and evaluate on real data with subject-disjoint splits, report separately from synthetic results | **Yes** for any fall-related use |
| Human-reviewed evaluation datasets | **Outstanding** | 30 RAG and 92 agent cases are draft | Independent reviewers check every label; record reviewer and date; re-run the evaluations | **Yes** before quoting evaluation results as validated |
| Multi-replica recovery | **Not designed** | Startup recovery assumes one backend process (P7-23 residual); capacity ~10 active users per process (P7-19) | Lease or leader election for workflow recovery, shared LLM concurrency limit, load test with replicas | **Yes** for scaled deployment |
| Security exceptions E1–E9 | **Accepted for local use** | [supply-chain.md](supply-chain.md), [residual-risk-register.md](residual-risk-register.md) | Managed services instead of E4/E5 images, hash-pinned builds (E8), monthly re-pin and re-scan, re-assess E3 when Debian fixes ship | Partly (E4, E5, E8 for production) |
| Open findings P7-07, P7-13, P7-16 | **Open** | `security-reports/stage11/open-findings-recheck.txt` | Least-privilege role; encryption at rest; record dataset version | **Yes** (P7-07, P7-13) |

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
