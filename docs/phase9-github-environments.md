# Phase 9 — GitHub environments and deployment configuration

What a **repository administrator** must configure before `deploy-staging.yml` or `deploy-production.yml` can
run. Nothing here has been configured. **No deployment has been attempted, and production must not be deployed
until every item below exists and staging has passed.**

The workflows refuse to run without this setup: the deploy job's preflight step lists missing secrets and
variables by name and stops before contacting any host.

## 1. Repository settings

| Setting | Value |
|---|---|
| Settings → Actions → General → Workflow permissions | **Read repository contents** (the workflows request more per job only where needed) |
| Settings → Actions → General → Allow actions | "Allow actions created by GitHub", plus the SHA-pinned actions used: `actions/checkout`, `actions/setup-python`, `actions/setup-node`, `actions/upload-artifact` |
| Branch protection on `main` | Require a pull request, require the status checks `ML package…`, `Backend…`, `Frontend…`, `Operations config…` and `Docker build, supply chain, end-to-end`, disallow force pushes |
| Packages (GHCR) | `healthmax-backend`, `healthmax-frontend` and `healthmax-proxy` are created by the first deploy. Set their visibility to **private** and link them to this repository. |

## 2. Environment `staging`

Settings → Environments → **New environment** → `staging`

| Item | Type | Value (provided by the operator, not invented here) |
|---|---|---|
| Deployment branches | rule | **Selected branches: `main`** |
| `DEPLOY_HOST` | secret | DNS name or IP of the staging host |
| `DEPLOY_USER` | secret | A dedicated deploy account on that host. It is in the `docker` group and has no sudo. |
| `DEPLOY_SSH_KEY` | secret | Private half of an ed25519 key generated **only for staging deploys** (`ssh-keygen -t ed25519 -C healthmax-staging-deploy`). On the host, restrict the key in `authorized_keys` with `restrict,from="<GitHub runner egress or bastion>"`. |
| `DEPLOY_KNOWN_HOSTS` | secret | Output of `ssh-keyscan -t ed25519 <host>`, **verified out of band** against the host's real fingerprint |
| `DEPLOY_DIR` | variable | Checkout path on the host, e.g. `/opt/healthmax` |
| `PUBLIC_URL` | variable | `https://<staging hostname>` |

## 3. Environment `production`

The same items as staging, with production values. Use a **different** deploy key, host key and account. In
addition:

| Protection | Setting |
|---|---|
| Required reviewers | At least **2 named people** (not the person triggering). Enable "Prevent self-review". |
| Wait timer | Optional: e.g. 10 minutes |
| Deployment branches | `main` only |
| Admin bypass | **Off** ("Allow administrators to bypass configured protection rules" unchecked) |

The production workflow additionally requires:
* the commit must be on `main` with a successful CI run;
* the same commit must have a **successful `staging` deployment**;
* the dispatcher must type `deploy to production`.

## 4. Deployment hosts (prepared by the operator)

1. Docker Engine 24+ and Compose v2.24+ installed. The host firewall allows 22 (from the bastion or runner only),
   80 and 443.
2. `git clone` of this repository at `DEPLOY_DIR`, owned by the deploy user.
3. `infrastructure/env/<staging|production>.env` filled from the secret manager, mode `0600`
   (docs/phase9-deployment-guide.md §2–3). That includes:
   * the storage admin identity (`S3_ADMIN_*`);
   * `ALERT_*` for e-mail alerts;
   * `GRAFANA_ADMIN_PASSWORD`, if Grafana is used.
4. `docker login ghcr.io` on the host with a **read-only** token (`read:packages`), so it can pull the images.
5. Backups:
   * `BACKUP_AGE_RECIPIENTS_FILE` points at the public-key file;
   * `infrastructure/backup/backup-offsite.env` is configured;
   * a daily schedule runs `backup.py --encrypt` and then `offsite.py --latest`;
   * the first encrypted drill has passed with the **real** recovery keys on the recovery machine.
6. DNS records exist for `PUBLIC_HOSTNAME` and `files.<PUBLIC_HOSTNAME>`.

## 5. First run (in this order)

1. Run CI on `main` and make it green. **CI has never run on GitHub**, so expect to fix first-run issues there,
   not on a host.
2. Deploy to staging with that SHA. Check:
   * the public smoke test passes;
   * `/metrics` returns 404 publicly;
   * Grafana and Alertmanager are reachable only through the SSH tunnel;
   * a test alert e-mail arrives.
3. Run the backup, the off-host copy and an encrypted drill on staging.
4. Request the production deployment. The reviewers check the staging evidence before approving.

## 6. Rollback of this configuration

* Pausing deploys: disable the workflows (Actions → workflow → Disable) or remove the environment secrets.
  The preflight then stops every run.
* Revoking a deploy key: remove it from the host's `authorized_keys` and delete the `DEPLOY_SSH_KEY` secret.
