# HealthMax — Deployment runbook

Status 2026-11-25: **never executed.** Prerequisites S0–S14 are open
([healthmax-master-completion-tracker.md](healthmax-master-completion-tracker.md)). Detailed reference:
docs/phase9-deployment-guide.md and docs/phase9-github-environments.md. **Production is prohibited until
docs/final-production-readiness-report.md says otherwise.**

## Preconditions (all required)

1. The release SHA is on `main`, with a green CI run for that SHA.
2. GitHub environment configured:
   * environment-scoped secrets `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`;
   * variables `DEPLOY_DIR`, `PUBLIC_URL`;
   * deployment branch `main`;
   * production only: at least 2 required reviewers.
3. On the host:
   * `bash scripts/deployment/host_check.sh --deploy-dir <DEPLOY_DIR> --environment <env>` shows no FAIL;
   * encryption at rest evidenced.
4. `python scripts/deployment/preflight.py --environment <env> --deploy-dir <DEPLOY_DIR>` shows **0 FAIL, 0
   BLOCKED**.
5. Backups: two age public recipients and a working off-host copy; the last drill passed.
6. Account e-mail (P7-10): `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY` (starttls/tls), `SMTP_USERNAME`,
   `SMTP_PASSWORD`, `MAIL_FROM` in the env file; the production overlay sets `REQUIRE_EMAIL_VERIFICATION=true`,
   `MAIL_BACKEND=smtp` and `APP_PUBLIC_URL=https://PUBLIC_HOSTNAME`. The API does not start without them.
7. `ENCRYPTION_AT_REST_EVIDENCE` references the recorded evidence (the preflight stays BLOCKED otherwise).

## Deploy

1. GitHub → Actions → **Deploy to staging**, with the full 40-character SHA. Production: **Deploy to production**,
   the same SHA, and the typed confirmation; the reviewers then approve.
2. The workflow then:
   1. verifies the commit is on `main` with green CI (production also needs a successful staging deployment of the
      same SHA);
   2. builds, scans, pushes, signs and attests the images;
   3. verifies the signatures, SBOM and commit-bound provenance **before SSH**;
   4. on the host: encrypted backup → pull digests → migrate (head `0010` since 2026-11-25) → restart → readiness →
      public smoke test (`/` and `/login` 200; `/metrics`, `/readyz`, `/docs`, `/openapi.json` 404; HSTS).
3. Confirm in the job log that verification passed before the SSH step.

## Verify after deploying

* Probes as in docs/phase9-4-post-deployment-validation.md: authentication and the four roles, privacy, documents,
  AI fallback.
* Grafana and Alertmanager through an SSH tunnel only.
* One test alert, if approved.
* Audit log shows distinct client IPs.

## Rollback

* **Application:** re-run the deploy workflow with the previous good SHA (immutable, signed digests).
* **Schema:** migrations are upgrade-only. Restore the pre-deploy encrypted backup into an isolated project, validate
  it, then promote it ([healthmax-disaster-recovery-runbook.md](healthmax-disaster-recovery-runbook.md)).
* Migrations `0009` and `0010` only add nullable columns and a table, so the previous release runs on the new
  schema: redeploying the previous SHA needs no schema change.
* **Never** hand-edit the database or run downgrades in production.
