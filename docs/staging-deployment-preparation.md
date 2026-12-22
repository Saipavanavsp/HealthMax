# Staging deployment preparation (Phase 12) - workflow review

Reviewed 2026-11-25 against `.github/workflows/deploy-staging.yml`, `deploy-production.yml` and `deploy-reusable.yml`.
**Nothing was deployed.** The deploy workflows have **never run** (they register only once on `main`), so every
item that needs a real run, host or registry is BLOCKED; everything checkable without them was checked locally.

| # | Control | Where | Local verification (2026-11-25) | Status |
|---|---|---|---|---|
| 1 | Manual trigger only; production needs typed confirmation | `deploy-staging.yml`, `deploy-production.yml` | Preflight "GitHub deployment" static checks PASS | Verified (static) |
| 2 | Commit on `main` with green CI; production commit already live on staging | `verify` job | Static checks PASS | Verified (static); **BLOCKED** for a real run |
| 3 | Images built from the commit, Trivy-gated before push, SBOM generated | `build` job | Same gate passes in CI (run 45426299673, attempt 2) | Verified in CI |
| 4 | Immutable digests; keyless cosign signatures; SBOM and SLSA provenance attested | `build` job | Signing test 14/14 in CI with a disposable key (refusals: unsigned, tag reference, missing SBOM, missing provenance, wrong signer, other digest) | Verified with a test key; **keyless run BLOCKED (S14)** |
| 5 | Fail-closed verification before any host contact; accepted signer pinned to `deploy-reusable.yml@refs/heads/main` | `deploy` job, `scripts/deployment/verify_image.py` | Preflight checks ordering and pinning; the verifier refuses tag references (tested) | Verified (static + unit) |
| 6 | SSH: pinned host key (`StrictHostKeyChecking=yes`), deploy-only key, key removed afterwards | `deploy` job | Static check PASS | Verified (static); host **BLOCKED (S11)** |
| 7 | Least-privilege deploy identity | Host | Requirements in the deployment runbook; the deploy job holds no signing permission (`id-token` absent) | Static PASS; host **BLOCKED** |
| 8 | Environment-scoped secrets, reviewers | GitHub settings | Cannot be read from here | **BLOCKED (S9/S10/S12; PR1-04 plan limit)** |
| 9 | Encrypted backup before migrations; deploy stops without the recipients file | Host step | Backup/restore drill verified locally (2026-11-23); preflight checks the step exists | Verified locally; **BLOCKED** on the host (S2) |
| 10 | Migrations as the owner role in the `migrate` job; runtime role DML only | `docker-compose.yml`, CI least-privilege step | CI step passes; new migrations `0009` (`users.email_verified_at`, `account_tokens`) and `0010` (lease columns) pass upgrade -> `alembic check` -> downgrade -> upgrade locally | Verified |
| 11 | Backward compatibility for rollback | Migrations | `0009`/`0010` only **add** nullable columns and a table; the previous release ignores them, so redeploying the previous SHA works without a schema downgrade. `0009` marks existing accounts verified | Verified by review |
| 12 | Health checks and ordering | `compose up --wait`, container health checks, `/readyz` | `/healthz` and `/readyz` (database, Redis, storage, models, checkpoints) OK on the rebuilt local stack | Verified locally |
| 13 | Post-deployment smoke test | `deploy` job | **Extended in this pass**: `/` and `/login` 200; `/metrics`, `/readyz`, `/docs`, `/openapi.json` 404 at the proxy; HSTS present. YAML validated (actionlint in CI) | Prepared; **BLOCKED** (needs a deployment) |
| 14 | Rollback procedure | [healthmax-deployment-runbook.md](healthmax-deployment-runbook.md) "Rollback" | Re-run the workflow with the previous good SHA (signed digests); schema restore from the pre-deploy backup into an isolated project | Documented; **not rehearsed** on a host |
| 15 | Monitoring and alert verification | Prometheus rules (promtool in CI), Alertmanager e-mail | Rules valid; alert e-mail delivery **BLOCKED (S7/S8)** | Partly verified |
| 16 | Account e-mail (P7-10) | `docker-compose.prod.yml`, preflight | API refuses to start without verification + TLS SMTP; preflight section added | Verified locally; delivery **BLOCKED (S7)** |
| 17 | Multi-replica (P7-19/23) | - | The stack deploys one API replica; see [multi-replica.md](multi-replica.md) before scaling out | Single replica only |

## Local rehearsal commands (synthetic data, no external contact)

```
python scripts/deployment/test_preflight.py          # preflight logic with synthetic fixtures
python scripts/deployment/test_image_signing.py      # disposable key, local registry (also in CI)
python scripts/deployment/preflight.py --environment staging --env-file <synthetic env file>
docker compose -f docker-compose.yml -f docker-compose.prod.yml --env-file <synthetic env file> config --quiet
```

## Conclusion

The workflow is **prepared but BLOCKED**: it cannot be exercised end to end without the GitHub environments, a host,
DNS, the age recipients, an SMTP provider and a merge to `main` (S0-S14, [staging-prerequisites-checklist.md](staging-prerequisites-checklist.md)).
