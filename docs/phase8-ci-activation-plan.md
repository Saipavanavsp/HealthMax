# Phase 8: CI activation plan

Date: 2026-11-15. **CI has never run.** Nothing below has happened on GitHub; expected results come from local runs
and are labelled as such. After the first authorised push, every job result will be read from the actual GitHub
Actions run and recorded in [deployment-readiness.md](deployment-readiness.md); CI is not reported as passing until
that run exists.

## Workflow review (`.github/workflows/ci.yml`)

Triggers: pull requests and pushes to `main`. Permissions: `contents: read`. Concurrency: one run per ref.

| Job | Steps | Dependencies and environment | Expected result (local baseline) |
| --- | --- | --- | --- |
| `ml` | install `ml` with `[dev]` and `-c requirements.lock`; ruff; mypy (training code excluded); pytest; artifact checksum check | Python 3.11, pip cache keyed on `ml/requirements.lock`; no PyTorch (by design) | **30 passed, 1 skipped** (the PyTorch training module), simulated locally in a clean `python:3.11-slim` container (`security-reports/phase8/ci-sim-ml.log`). The training image's 34 includes the 4 PyTorch tests that CI skips |
| `backend` | Tesseract; `pip install -r requirements-dev.txt -c requirements-dev.lock`; ruff; mypy; pytest on SQLite; pytest on PostgreSQL; `alembic upgrade head` → `check` → `downgrade base` → `upgrade head`; pip-audit on both locks | Python 3.11; service `pgvector/pgvector:pg16` pinned by digest; tests use offline hash embeddings, a scripted LLM, local storage and inline jobs; migration 0004 creates the `vector` extension; `env.py` ignores LangGraph `checkpoint*` tables | SQLite **270 passed, 2 skipped**; PostgreSQL **272 passed** (`security-reports/stage11/`); migrations clean (checked locally from an empty database and on a data copy); pip-audit 0 (as of 2026-11-15) |
| `frontend` | `npm ci`; `eslint`; `tsc`; Vitest; `next build`; `npm audit --omit=dev --audit-level=high` | Node 24 (local v24.19.0, npm 11.17.0); npm cache keyed on the lockfile | **54 passed**; lint, types and build clean; npm audit production 0 |
| `e2e` (needs the three jobs above) | generate `.env` from `.env.example` with random secrets and `LLM_PROVIDER=none`; `docker compose up --build --wait`; Gitleaks history scan (`.gitleaks.toml`); Trivy gate on fixable HIGH/CRITICAL in the backend and frontend images; Playwright (Chromium) | all six edited variables are active in `.env.example`; images built from digest-pinned bases; backend build downloads the embedding and re-ranking models from Hugging Face | **8 passed** with `LLM_PROVIDER=none`, simulated locally (`security-reports/phase8/ci-sim-e2e-no-llm-junit.xml`); Trivy gate exit 0 on the current images; Gitleaks: no leaks expected once the current working tree is committed |

Coverage against the requested plan: backend on PostgreSQL and SQLite, ML tests, frontend tests, lint and type
checks, build checks, secret scanning, dependency and image scanning, and migration checks are all present.
Not in CI: the GPU/CUDA model check, the AI red-team and the recovery drill (need a local GPU, Ollama or Docker
fault injection); they remain local procedures ([regression-testing.md](regression-testing.md)).

## Risks for the first run (none verified on GitHub yet)

| Risk | Likelihood | If it happens |
| --- | --- | --- |
| New advisories published after 2026-11-15 make pip-audit, npm audit or the Trivy gate fail | Medium (scanners use live databases) | Triage: fix by re-pinning and rebuilding, or document a new exception with a reason. Never relax the gate to get a green run |
| `ubuntu-latest` ships a different Tesseract version, changing OCR output in the OCR tests | Low–medium | Inspect the failing assertion; fix the test's tolerance only if the behaviour is still correct |
| Hugging Face download during the backend image build is slow or rate-limited | Low | Re-run the job; consider caching the model layer |
| Runner time or disk (backend image ~1.8 GB plus service images) | Low | Free disk in the job or split the e2e job |
| Flaky end-to-end timing (Playwright retries once in CI) | Low | Report retries as flaky, never as clean passes; investigate |
| Gitleaks scans only the fetched history (`actions/checkout` fetches one commit by default) | Certain after the first push | Recommendation R5: `fetch-depth: 0` in the e2e job (separate, approved change) |
| Third-party actions pinned by tag (`@v4`, `@v5`) can change | Low | Recommendation R5: pin by commit SHA |

## Proposed commands

PowerShell, from the repository root. **Every step that changes git state waits for your explicit approval.** Values in
angle brackets are yours to provide; nothing is filled in on your behalf.

### 1. Author identity (after you provide name and e-mail)

```powershell
git config user.name  "<YOUR NAME>"      # repository-local; add --global only if you want it everywhere
git config user.email "<YOUR E-MAIL>"     # consider a GitHub no-reply address if you do not want to publish yours
git config --get user.name; git config --get user.email
```

### 2. Evidence policy (after you approve it)

Add the rules from [git-evidence-policy.md](git-evidence-policy.md#proposed-gitignore-rules) to `.gitignore`, then
check (read-only):

```powershell
git status --short | Select-String "security-reports"            # raw *.json scan files must no longer be listed
git check-ignore -v security-reports/stage10/trivy-healthmax-backend_local.json
```

### 3. Review the proposed commit (read-only)

```powershell
git add -A --dry-run | Measure-Object        # what would be staged; changes nothing
git add -A --dry-run | Select-String "\.env$|load-tokens|test-results|datasets|embedding-cache|\.db$"   # must print nothing
```

### 4. Stage (requires approval: changes the index)

```powershell
git add -A
git status --short | Measure-Object
docker run --rm -v "${PWD}:/src:ro" zricethezav/gitleaks:v8.30.1 git /src --staged --redact --no-banner --config /src/.gitleaks.toml
```

The Gitleaks step must report no leaks. If it does report one, stop: unstage with `git restore --staged <file>`
(index only, the file is untouched) and investigate.

### 5. First commit (requires approval)

```powershell
git commit -m "HealthMax AI: phases 1-7 and Phase 8 repository baseline" -m "Local demonstration system with synthetic data; not for real patients. See docs/phase7-final-security-report.md."
git log --stat -1 | Select-Object -First 20
```

### 6. Remote (after you provide the URL of a private repository)

```powershell
git remote add origin <REPOSITORY URL>
git remote -v
```

### 7. Push (requires approval)

```powershell
git push -u origin main
```

### 8. Inspect the actual CI run (after the push)

```powershell
gh run list --branch main --limit 5
gh run watch <RUN ID> --exit-status
gh run view <RUN ID> --json jobs --jq ".jobs[] | {name, conclusion, steps: [.steps[] | select(.conclusion != \"success\") | {name, conclusion}]}"
gh run view <RUN ID> --log-failed            # only if a job failed
```

Every job and gate result, with the run URL, will be recorded in [deployment-readiness.md](deployment-readiness.md)
and [production-readiness-checklist.md](production-readiness-checklist.md). A failing job is reported as failing
with its root cause; security gates are not weakened to obtain a green run.
