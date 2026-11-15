# Phase 7 Stage 11 evidence run (2026-11-15)

Stage 10 ran every suite but saved only part of its output (scan reports, test IDs, live-check JSON); the console
results of the test suites were recorded in `docs/regression-testing.md` only. To make the regression auditable,
Stage 11 re-ran those suites on the final code and images and saved machine-readable output here. The results are
identical to the Stage 10 figures. No secret values: Gitleaks ran with `--redact`.

| File | Content |
| --- | --- |
| `backend-postgresql-junit.xml`, `backend-postgresql.log` | backend suite on PostgreSQL 16 + pgvector: 272 tests, 0 failures, 0 errors, 0 skipped |
| `backend-sqlite-junit.xml`, `backend-sqlite.log` | backend suite on SQLite: 272 collected, 270 passed, 2 skipped (PostgreSQL-only), 0 failures |
| `backend-static.log` | ruff check, ruff format, mypy: clean |
| `ml-junit.xml`, `ml-tests.log` | ML package: 34 tests, 0 failures, 0 skipped |
| `ml-regression-check-cpu.log`, `ml-regression-check-gpu.log` | artifact checksums, tamper refusal, provenance, inference with every served model, CPU/CUDA equivalence |
| `frontend-unit-junit.xml`, `frontend-unit.log` | Vitest: 54 tests, 0 failures |
| `frontend-static-and-build.log` | `tsc`, ESLint, production build: exit code 0 each |
| `playwright-junit.xml`, `playwright.log` | Playwright against the Docker stack with local `qwen3:8b`: 8 tests, 0 failures |
| `migrations-empty-database.log`, `migrations-copy-of-dev-data.log` | base → head → base → head on an empty database; head → -1 → head on a copy of the development data; `alembic check` |
| `trivy-healthmax-*.json`, `sbom/*.cdx.json` | Trivy scan and CycloneDX SBOM of the final backend and frontend images (rebuilt in Stage 10 after the last code fixes) |
| `docker-state.txt` | service health, published ports, `/readyz`, image IDs, pinned digests |
| `container-probe.txt` | user, capabilities, `no_new_privs`, write tests, tools present, Docker restrictions per service |
| `connectivity-and-embeddings.txt` | Ollama and object-storage connectivity from the backend; Ollama and fastembed embedding providers |
| `open-findings-recheck.txt` | live re-check of open findings P7-03, P7-06, P7-07, P7-13, P7-16 |
| `gitleaks-worktree.json`, `gitleaks-staged.json` | secret scan of the working tree (incl. ignored files) and the git index |
| `git-state.txt` | read-only git inspection |
| `cleanup.txt` | synthetic accounts erased after this run; residual data counts; object storage empty |

Earlier evidence: `security-reports/stage9/` (supply chain), `security-reports/stage10/` (scans, test IDs),
`backend/app/security/results/` (Stage 7 probe, load, soak, latency, red-team; Stage 8 and 10 recovery drills).
