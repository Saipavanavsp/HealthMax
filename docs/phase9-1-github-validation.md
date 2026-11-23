# Phase 9.1 — GitHub workflow and environment validation

Date: 2026-11-18.

**Status: BLOCKED — GitHub administrator configuration required.**
* No GitHub environment, secret, variable, reviewer or deployment host exists or was created.
* No GitHub token was requested or used.
* No workflow has run on GitHub: CI has never executed there.
* No deployment was attempted.

Everything below was verified locally against the workflow files.

## Static validation (workflow files)

| Check | Result | Evidence |
|---|---|---|
| Syntax and shell lint | PASS | actionlint 1.7.12 (pinned by digest): 0 findings across `ci.yml`, `deploy-reusable.yml`, `deploy-staging.yml`, `deploy-production.yml`, `security-rescan.yml` |
| Actions pinned to full commit SHAs | PASS | preflight check "actions pinned to commit SHAs" |
| Default token read-only (`permissions: contents: read` at the top level) | PASS | all workflows. Extra rights are granted per job only: `packages: write` for the build/push job, `actions: read` and `deployments: read` for verification. |
| No automatic deployment (`workflow_dispatch` only) | PASS | both deploy workflows have no push, pull_request or schedule trigger |
| Branch restriction | PASS (in-workflow) | `verify` requires the commit to be on `main` (`compare/main...SHA` is identical or behind) and a successful CI run for that SHA |
| Production gates | PASS (in-workflow) | typed confirmation `deploy to production`; the same SHA must have a **successful staging deployment**; the deploy job uses `environment: production`, so the environment's required reviewers apply once configured |
| Preflight before host contact | PASS | first step of the deploy job; the SSH configuration is the second step (verified by parsing the YAML) |
| SSH host verification | PASS | `StrictHostKeyChecking=yes` and `BatchMode=yes`; the known_hosts content comes from the `DEPLOY_KNOWN_HOSTS` secret, verified out of band; the deploy key is removed in an `always()` step |
| Injection safety | PASS (fixed in 9.1) | `inputs.sha` must be 40 hex characters. **New:** `DEPLOY_DIR` must be an absolute path of `[A-Za-z0-9._/-]` (it is embedded in the remote command). An injection attempt (`/opt/x'; touch /tmp/pwned; '`) is refused by the preflight. |
| Artifact provenance | PARTIAL | images tagged with the commit SHA (immutable), Trivy gate before push, CycloneDX SBOM artifact per deploy. **No signature or build attestation** (e.g. `actions/attest-build-provenance` or cosign) yet; recommended before production. |
| Secret exposure | PASS (review) | secrets reach steps only through `env:`, never inline in `run:`; preflight passes booleans (`secrets.X != ''`) rather than values; no `set -x`; the remote command receives image names, SHA and directory only. Application secrets stay in the host's env file and never transit GitHub. |
| Rollback | Documented | re-run the deploy workflow with the previous good SHA (immutable images); schema rollback only by restoring the pre-deploy backup (docs/phase9-deployment-guide.md, "Rollback") |

## Local execution of the deploy preflight step

The step's script was extracted from `deploy-reusable.yml` and run under bash in a container with simulated
configuration flags (no secrets):

| Scenario | Exit | Output |
|---|---|---|
| Nothing configured | 1 | Lists all 6 missing items: secrets DEPLOY_HOST, DEPLOY_USER, DEPLOY_SSH_KEY, DEPLOY_KNOWN_HOSTS; variables DEPLOY_DIR, PUBLIC_URL |
| `http://` URL, known_hosts missing | 1 | Lists DEPLOY_KNOWN_HOSTS and PUBLIC_URL (https required) |
| Injection attempt in DEPLOY_DIR | 1 | "variable DEPLOY_DIR (absolute path, [A-Za-z0-9._/-] only)" |
| Fully configured (dummy flags) | 0 | "environment staging: deployment configuration present" |

The repository preflight (`scripts/deployment/preflight.py`) repeats the static checks and reports the GitHub
environment as **BLOCKED** until an administrator has configured it.

## Administrator setup checklist

Follow docs/phase9-github-environments.md. Tick each item when it is done, and record who did it and when.

- [ ] Actions settings: workflow permissions "Read repository contents"; allowed actions restricted as documented
- [ ] Branch protection on `main`: PR required, the 5 CI checks required, no force push
- [ ] Environment `staging`: deployment branch `main`; secrets `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY` (staging-only key), `DEPLOY_KNOWN_HOSTS` (verified fingerprint); variables `DEPLOY_DIR` (safe absolute path), `PUBLIC_URL` (https)
- [ ] Environment `production`: same items with **different** key, host and account; **2+ required reviewers**, prevent self-review, admin bypass off, branch `main`
- [ ] GHCR packages private; host logged in with a read-only (`read:packages`) token
- [ ] Hosts prepared (docs/phase9-github-environments.md §4), including the env file, backups and DNS
- [ ] First green CI run on GitHub; then the staging deploy; then the production request

Do not paste tokens, keys or secrets into chat or issues. Enter them only in GitHub's secret settings.

## Phase 9.2 update (2026-11-19): signing and attestation implemented

* **Artifact provenance is now implemented:** keyless cosign signatures, a CycloneDX SBOM attestation and SLSA v1
  provenance attestations in the build job; fail-closed verification before any host contact; digest-only images.
  See docs/phase9-deployment-guide.md, "Image signing and verification".
* **Locally verified** with an isolated registry and a disposable test key: 7/7 scenarios, in
  `scripts/deployment/test_image_signing.py`.
* **The keyless path on GitHub is unverified (BLOCKED):** it needs a real workflow run.
* **Hardening of the `DEPLOY_DIR` check:** it now also refuses `..` segments and system directories. Six local
  scenarios pass.
* **Deploy step order** (verified by parsing the YAML): preflight (1), checkout (2), cosign installer (3), image
  verification (4), SSH (5).