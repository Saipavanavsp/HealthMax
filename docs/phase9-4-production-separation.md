# Phase 9.4 — Production separation (Stage 12)

Date: 2026-11-23. **No production action was taken or prepared in this phase.** Production stays reachable only
through `deploy-production.yml`, and its gates cannot be satisfied without separate, explicit authorization in a
future phase.

## Gates in the repository (verified statically)

| Control | How it is enforced | Status |
|---|---|---|
| Manual only | `workflow_dispatch`; no push, pull-request or schedule trigger (preflight check) | PASS |
| Typed confirmation | `confirm` must equal `deploy to production` | PASS |
| Commit on `main` with green CI | `verify` job: `compare/main...SHA` is identical or behind; a successful `ci.yml` run exists for the SHA | PASS |
| Same commit proven on staging first | `verify` job: a **successful staging deployment** of the same SHA must exist | PASS (unreachable today: no staging deployment) |
| Human approval | Deploy job uses `environment: production`; its **required reviewers** gate it | **BLOCKED**: environment not configured (S10) |
| Signed, attested images; commit-bound provenance | Same verification as staging, fail-closed before SSH | PASS (local tests) |
| Backup before migrations | Encrypted backup on the host; stops without recipients | PASS (static) |

## Separation requirements (to be configured by the administrator and operator)

| Requirement | Mechanism | Status |
|---|---|---|
| Two required production reviewers, no self-review, no admin bypass | GitHub environment `production` protection rules | BLOCKED (S10) |
| Deployment branch `main` only | Environment deployment-branch rule (also stops a modified workflow on another branch from reading production secrets) | BLOCKED (S9) |
| Separate credentials | **Environment-scoped** secrets (not repository secrets): `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS` differ from staging's. A staging run cannot read production secrets | BLOCKED (S9) |
| Separate application secrets | `production.env` on the production host only. The preflight (new) **FAILs** if any production secret equals a staging or development value | Rule PASS; file BLOCKED |
| Separate database and storage | Separate host or managed instances; separate bucket and identities | BLOCKED |
| Production backup keys | Own two-custodian key pair set; own off-host destination | BLOCKED |
| Production encryption at rest | As docs/phase9-4-encryption-at-rest.md, verified separately | BLOCKED |
| Production TLS | `TLS_MODE=acme` on the production hostname; the preflight FAILs `internal` in production | Rule PASS |
| Production host | Separate host; `host_check.sh --environment production` | BLOCKED |
| Rollback | Previous signed SHA through the same gates; schema rollback only via isolated restore | Documented; NOT TESTED |

## Additional production blockers (unchanged)

* E10 risk decision.
* Independent penetration test.
* Clinical safety review.
* ML validation (UP-Fall, human-reviewed evaluation labels).
* Privacy and regulatory review.
* A successful staging deployment of the same commit.

The product must not handle real patient data until all of these are closed.
