# Software supply chain: dependencies, containers and secrets (Phase 7, Stage 9)

Scans run on 2026-11-15 against the code and images in this repository. Raw reports, SBOMs and the scanner
configuration are in [`security-reports/stage9/`](../security-reports/stage9/README.md). Automated scans find
*known* vulnerabilities only; they are not a penetration test and do not prove the absence of vulnerabilities.

## Tools

| Tool | Version | Scope |
| --- | --- | --- |
| pip-audit | 2.9.0 | exact installed versions (`pip freeze`) of the backend runtime, backend dev/test and ML images (PyPI advisory data) |
| npm audit | npm 11.17.0 | frontend `package-lock.json`, all and production-only |
| Trivy | 0.69.3 (digest in `scanner-digests.txt`) | OS and language packages in every image the stack runs; Dockerfile misconfiguration; secrets in image layers; SBOM generation and SBOM scanning |
| Gitleaks | 8.30.1 | the whole working tree (including ignored files) and the git index |
| Bandit | 1.8.6 | `backend/app` and `ml/healthmax_ml` (tests excluded) |

Trivy 0.69.3 was chosen deliberately: later 0.69.x releases and images were affected by the March 2026 Trivy
supply-chain compromise. Scanners received package names and versions only, never project data.

## Results before and after remediation

**Python (pip-audit).** Application libraries: **0 known vulnerabilities** in all three environments (122, 161 and
136 packages). The only findings were the packaging tools: pip 24.0 (6 advisories) and setuptools 79.0.1 (2), present
in every image. `torch 2.11.0+cu128` is not on PyPI and was covered by Trivy instead (below).

**Frontend (npm audit).** Production dependencies: **0**. All dependencies: 7 moderate, one root cause (`minimatch`
ReDoS, GHSA-g3hv-75wg-m249 / CVE-2026-118764) inside `typescript-eslint`. Unchanged after remediation (exception E1).

**Images (Trivy, HIGH and CRITICAL with a fix available).**

| Image | Before | After | What changed |
| --- | --- | --- | --- |
| `healthmax-frontend:local` | 6 HIGH, 13 MEDIUM, 1 LOW (all in the npm CLI bundled with the Node image, plus Alpine zlib) | **0 findings of any severity** | npm/npx/corepack/yarn removed from the runtime stage; `apk upgrade` |
| `healthmax-backend:local` | 6 HIGH, 13 MEDIUM, 4 LOW (Debian zlib; `wheel` and `jaraco.context` vendored in pip/setuptools) | **0 fixable**; 1 CRITICAL + 133 HIGH without an upstream fix (E3) | `apt-get upgrade` at build; pip, setuptools and wheel removed from the runtime image |
| `redis:7-alpine` | 5 HIGH (openssl, musl, zlib) | 0 HIGH, 1 MEDIUM | fresh upstream patch build, pinned by digest |
| `pgvector/pgvector:pg16` | 1 CRITICAL, 27 HIGH fixable | 1 CRITICAL, 25 HIGH fixable (upstream) | fresh upstream build pinned; remaining items are in the upstream image (E4) |
| `chrislusf/seaweedfs:4.53` | 1 HIGH (`golang.org/x/net/html`) | unchanged (upstream) | pinned by digest (E5) |
| `healthmax-backend:dev` (tests only) | n/a | 1 HIGH: false positive (F3) | pip 26.3 / setuptools 84.2.1 |
| `healthmax-ml:dev` (offline training only) | 3 HIGH fixable (Debian zlib ×2, F3) | 1 HIGH: false positive (F3); 46 HIGH/CRITICAL without a Debian fix (same class as E3) | `apt-get upgrade`; pip 26.3; torch and every package pinned |

**Re-scan after remediation (pip-audit on the rebuilt images).** Backend runtime: 120 packages, **0** known
vulnerabilities (pip, setuptools and wheel are no longer in the image). Backend dev/test: 160 packages, **0** (pip
26.3, setuptools 84.2.1). ML training image: 134 packages, 2 advisories, both in setuptools 81.0.0 (E9; torch caps
setuptools below the fixed releases); torch itself is covered by Trivy (E2).

## Validation after the changes (2026-11-15)

| Check | Result |
| --- | --- |
| Images rebuilt from the pinned Dockerfiles | backend runtime, backend dev, frontend, ML; each image's installed packages identical to its lock (120, 157, 132 packages) |
| Stack start with the hardened Compose file | all five services healthy; `/readyz` ok |
| Backend tests | **271 passed** on PostgreSQL; **269 passed, 2 skipped** (PostgreSQL-only) on SQLite; ruff, format, mypy clean (counts at Stage 9; one test was added in Stage 10: 272 / 270 + 2, see [regression-testing.md](regression-testing.md)) |
| ML package tests | **34 passed** in the rebuilt ML image; ruff, format, mypy clean; model artifact checksums verified; `pip check` clean |
| Frontend | `tsc` and ESLint clean; **53** unit tests passed; production build succeeded |
| Database migrations | upgrade/downgrade/upgrade round trip on a copy of the development database; `alembic check`: no drift |
| Playwright (7 flows, Docker stack with read-only, capability-free containers) | **7 passed**. A first run failed 1 flow because a library document left by the Stage 7 load test was visible to every user; the load-test cleanup now also removes that document, and the re-run passed |
| Functional smoke on the hardened stack | document upload, OCR and embedding; LLM answer; activity, fall-like and anomaly inference; agent workflows; restart recovery; storage outage; expired approval: all as before, no permission errors in the logs |
| CI gate dry run | Trivy `--ignore-unfixed --severity HIGH,CRITICAL --exit-code 1`: backend and frontend images pass |

**Python lockfiles as SBOMs (Trivy).** `backend/requirements.lock` and `requirements-dev.lock`: **0
vulnerabilities**. `ml/requirements.lock`: 1 LOW (torch, E2).

**Bandit.** 21 issues (1 high, 6 medium, 14 low) before triage; 18 after the fixes (B608 ×4, B105 ×4, B311 ×6,
B404, B603, B112, B101), all false positives or accepted as below, none high:

| Issue | Location | Verdict |
| --- | --- | --- |
| B613 trojan-source: bidirectional control characters in source | `app/rag/pdf.py:99-100` (and 3 test strings) | **Fixed.** The characters were inside the regex that *strips* invisible characters from document text; they are now written as `\u` escapes (identical behaviour), so source review cannot be misled. A repository-wide scan found no other occurrences in project code |
| B614 `torch.load` without `weights_only` | `ml/healthmax_ml/training/nn.py:88` | **Fixed** (`weights_only=True`); it reloads a checkpoint the same function wrote, so the risk was low |
| B310 `urlopen` with any scheme | `ml/healthmax_ml/datasets/download.py:50` | **Fixed**: HTTPS-only check before download |
| B608 SQL built from strings | `app/security/recovery_drill.py` | False positive: test tooling; only `uuid.UUID`-validated ids are interpolated |
| B105 hard-coded passwords | `app/security/*` | False positive: passwords of throw-away synthetic test accounts the tools create and delete |
| B311 `random` | simulators and load tooling | False positive: simulated data, not security |
| B404/B603 `subprocess` | `recovery_drill.py` | Accepted: fixed `docker compose` arguments, no shell |
| B112, B101 | `rag/pdf.py:443`, `train_fall.py:175` | Accepted: intentional per-page skip; assertion in an offline training script |

## Secrets

| Scan | Result |
| --- | --- |
| Gitleaks, git index (everything that would be committed) | 1 finding: `DEFAULT_PASSWORD` in `backend/app/tests/conftest.py`, the password of synthetic test users in the throw-away test database. **False positive** |
| Gitleaks, working tree including ignored files | `.env`: 4 real local secrets (`POSTGRES_PASSWORD`, `JWT_SECRET_KEY`, `S3_SECRET_ACCESS_KEY`, `REDIS_PASSWORD`). Expected: `.env` is git-ignored, not in the index, and excluded from every Docker build context. `test_privacy.py`: the public example JWT (`sub: 1234567890`), verified **not** signed with the project key. The remaining hits were CVE text and hashes inside the scan reports themselves |
| Git history | The repository has **no commits** yet, so there is no history to scan; the index scan covers what the first commit would contain. Re-run `gitleaks git` once history exists |
| Trivy, image layers | Frontend: 0. Backend: 11 "GCP service account" hits, all in Anthropic SDK docstrings containing the literal text `{"type": "service_account"}`. **False positive** |
| Tracked sensitive files | No `.env`, key, certificate, token or credential files tracked; `load-tokens.json` (Phase 7 load-test tokens) is git-ignored and deleted |
| Patient data | Only simulated data and fictional PDFs exist. Raw datasets, embedding caches, MLflow runs and uploaded documents are git-ignored. Trained model artifacts (versioned, ~3 MB) are tracked by design |

Gitleaks reports were written with `--redact`; no secret value appears in any report or document.

## Changes made

**Pinning and lockfiles.**
- `backend/requirements.lock` (120 pins), `backend/requirements-dev.lock` (157) and `ml/requirements.lock` (132) record
  the exact versions of the images that passed the full test suite. Builds install with `-c <lock>`;
  `requirements.txt` keeps the human-edited ranges. Verified: a clean rebuild of the API image reproduces the
  lock exactly (120/120 packages identical).
- Build tools pinned in builder stages (`pip==26.3`, `setuptools==84.2.1`); torch pinned (`2.11.0+cu128`).
- Every base and service image pinned by digest: `python:3.11-slim`, `node:24-alpine`, `pgvector/pgvector:pg16`,
  `redis:7-alpine`, `chrislusf/seaweedfs:4.53`.
- `frontend/package-lock.json` unchanged (`npm ci` enforces it; consistent apart from E6).

**Images.**
- Backend runtime: Debian security updates at build; pip, setuptools and wheel removed (nothing can be
  pip-installed into a running container); code, migrations, entrypoint and model artifacts owned by root and
  read-only for the `app` user; `nologin` shell; embedding cache readable but not writable.
- Frontend runtime: Alpine updates; npm, npx, corepack and yarn removed; files owned by root; only `.next/cache`
  writable.
- No build tools in either runtime image (compilers and pip stay in the builder stages). The base OS package
  manager (`apt-get` in the backend, `apk` in the frontend) is still present; it cannot be used at runtime (non-root
  user, read-only root filesystem, no capabilities: verified in the Stage 10 container probe). Stage 9 wording that
  said "no package managers" was corrected in Stage 10.

**Compose.**
- Backend and frontend: `read_only: true` root filesystem with `tmpfs` for `/tmp` (and the Next.js cache),
  `cap_drop: [ALL]`, `no-new-privileges`. Database, Redis and object storage: `no-new-privileges` (they need
  their own entrypoint privileges to drop to their service users).
- Already in place and re-verified: non-root `app` users, CPU and memory limits on every service, health checks
  on every service, `restart: unless-stopped`, all ports bound to `127.0.0.1`, secrets only via `.env` and
  environment variables (never baked into images; `.dockerignore` excludes `.env*`).

## Exceptions and accepted risks

| ID | Severity | Package / item | Fix available | Why accepted | Revisit when |
| --- | --- | --- | --- | --- | --- |
| E1 | Moderate | `minimatch` 10.2.6 in `typescript-eslint` 8.72.2 (dev only) | 11.0.1, outside the range the latest `typescript-eslint` accepts | Never shipped; the linter only expands the project's own glob patterns. Forcing a major override inside the linter is the kind of blind upgrade this stage avoids | `typescript-eslint` accepts minimatch 11 |
| E2 | Low | `torch 2.11.0+cu128`, CVE-2025-3000 (`torch.jit.script`) | 2.13.0 | Offline training image only; the API has no PyTorch; needs local code execution. Upgrading changes GPU support and training reproducibility | next model retraining |
| E3 | 1 Critical, 133 High | Debian 13 packages in the backend image: Kerberos libraries (56 findings), libxml2 (incl. the CRITICAL CVE-2026-6653, a DoS via crafted XML), tesseract/leptonica, util-linux | **No Debian fix published** (`affected` 132, `will_not_fix` 1, `fix_deferred` 1) | No GSSAPI/Kerberos authentication is configured; the API does not parse untrusted XML (the only XML it reads is S3 responses from the project's own object store, via Python's expat parser, which also has unfixed HIGH findings here); OCR input is size- and time-limited in a background worker; the container is non-root, capability-free and read-only | Debian publishes fixes: rebuild (the build applies updates) and re-pin |
| E4 | 1 Critical, 25 High fixable | `pgvector/pgvector:pg16`: Go stdlib in `gosu` 1.24.6 (TLS, x509, net/http issues); the `apt` finding of the older image is fixed in the pinned build (Stage 11 check: all 26 fixable items are in `gosu`) | upstream rebuild | `gosu` only drops privileges at container start and does no networking; the database port is bound to `127.0.0.1`. Building a custom PostgreSQL image is out of scope for local use | new upstream pg16 build; for production use a managed PostgreSQL |
| E5 | High | SeaweedFS 4.53: `golang.org/x/net/html` DoS | upstream rebuild | Local object store on `127.0.0.1`; the HTML parser is not on the S3 API path the app uses | next SeaweedFS release; production uses managed object storage |
| E6 | Info | `@tailwindcss/oxide-wasm32-wasi` (optional WASM fallback) declares `@emnapi/*` ranges that differ from the versions it bundles, so `npm sbom` refuses the full tree | n/a (upstream packaging) | Never installed on Linux/Windows x64; `npm ls` shows 0 problems outside optional packages; `npm ci` succeeds. The full SBOM is generated by Trivy from the lockfile instead | Tailwind release |
| E7 | High (config) | `ml.Dockerfile` runs as root, no HEALTHCHECK (Trivy DS-0002, DS-0026) | n/a | Offline training/evaluation image, not part of the running stack, with the source bind-mounted for editing; a batch job has nothing to health-check | if the image is ever used in a shared or automated environment |
| E9 | Medium (build tool) | `setuptools 81.0.0` in the ML training image: PYSEC-2026-3447, GHSA-xmj3-9gf7-h52w | 83.0.0 / 84.1.0, but torch 2.11 requires `setuptools<82` | Build tool in the offline training image; 81.0.0 is the newest release torch accepts (the PyTorch index alone would have installed 78.1.0, with one more advisory). Not present in the API image | torch upgrade (with E2) |
| E17 | Medium–High | Backend runtime and dev locks (added 2026-12-28, after the CI audit had been failing since 2026-12-22): `orjson 3.13.0` PYSEC-2026-4403, -4404, -4405, -4406 (hash-collision key substitution in `loads`, heap overflows in `dumps`, use-after-free on a released `memoryview`); `pillow 13.0.0` CVE-2026-137940 / GHSA-rr9w-vmjp-9cg9 (`ImageMath` `INT32_MIN / -1` crash) | **None**: 3.13.0 and 13.0.0 are the newest releases and the advisories list no fixed version (all orjson releases from 3.5.0 are affected by -4405) | orjson is a transitive dependency only (`langgraph-checkpoint-postgres`, `langgraph-sdk`, `langsmith`). The app's checkpointer (`PostgresSaver`) does not call orjson; the orjson users (the LangGraph Postgres *store*, the LangGraph client SDK and LangSmith) are not imported by `backend/app`, and LangSmith tracing is forced off (`telemetry.guard_langsmith`). Pillow's bug is only in `ImageMath`, which neither the app nor fastembed, pdfplumber, pytesseract or fpdf2 calls. CI ignores exactly these IDs (`.github/workflows/ci.yml`), so any other or new advisory still fails the build | a fixed orjson or Pillow release: upgrade the pin (see "Dependency updates"), remove the `--ignore-vuln` flags. Check at least monthly |
| E8 | Info | ~~Lockfiles pin versions, not hashes~~ **Resolved**: backend 2026-11-25, ML training image and ML CI job 2026-11-26 (see "Hash-pinned backend lockfiles" and "Hash-pinned ML lockfiles") | - | - | - |

False positives (not vulnerabilities): **F1** the Gitleaks test-password and example-JWT hits; **F2** the Trivy
"GCP service account" hits in Anthropic SDK docstrings; **F3** `setuptools 70.3.0` in the dev image: it is the
`pkg_resources` copy listed in pip 26.3's `_vendor/vendor.txt`, while the advisories concern setuptools'
`package_index` and build code, which pip does not vendor.

## Hash-pinned backend lockfiles (E8, 2026-11-25)

`backend/requirements.lock` (runtime, 120 packages), `backend/requirements-dev.lock` (dev/test/CI) and
`backend/build-tools.lock` (pip, setuptools) carry the SHA-256 of every distribution file published for each pinned
version. The image and CI install with:

```
pip install --require-hashes -r build-tools.lock
pip install --require-hashes --no-deps -r requirements.lock        # or requirements-dev.lock
pip install --no-deps --no-build-isolation ./ml                    # local package; adds no dependencies
pip check
```

Conversion evidence: the versions are identical to the previous (unhashed) locks - verified by comparing the package
sets, and by comparing the installed distributions of the rebuilt API image with the previous image (121 = 120 + the
local `healthmax-ml`, identical). The dev lock also lists `pip==26.3` (the pinned installer; `pip-audit` depends on
it). `pip-audit --require-hashes` reports 0 known vulnerabilities for both locks.

## Hash-pinned ML lockfiles (E8 remainder, 2026-11-26)

| File | Content | Used by |
|---|---|---|
| `ml/build-tools.lock` | pip 26.3, setuptools 81.0.0 (torch requires <82; exception E9) | ML image, ML CI job |
| `ml/requirements.lock` | Full training/evaluation set, 132 packages including `torch==2.11.0+cu128` (PyTorch CUDA 12.8 index as an extra index) | `infrastructure/docker/ml.Dockerfile` |
| `ml/requirements-ci.lock` | The 24-package subset that `pip install -e ".[dev]"` needs (no PyTorch/MLflow) | CI `ml` job |

Generated with the documented resolver command (below) in the pinned `python:3.11-slim` image, with
`--extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match` for the training lock
and `-c requirements.lock` (constraints) for the CI subset. **No version changed**: the resolver's `name==version`
set equals the previous lock exactly, plus `setuptools==81.0.0` (torch's own dependency, the version the Dockerfile
already installed), which moved to `build-tools.lock`. Install order everywhere: `build-tools.lock` with
`--require-hashes`, then the lock with `--require-hashes --no-deps`, then the local package with
`--no-deps --no-build-isolation`, then `pip check`. The Dockerfile no longer installs torch from a separate,
unhashed command.

Evidence (local, 2026-11-26): CI path in a clean pinned container - hash-checked install, `pip check` clean, ruff,
mypy, **pytest 33 passed / 1 skipped** (30/1 before plus 3 new P7-16 tests), committed artifact checksums verified.
Training image built without cache: installed set equals the lock (132/132 at the locked versions, plus pip and
setuptools from `build-tools.lock`; `wheel 0.46.3` comes preinstalled in the pinned base image); torch
2.11.0+cu128; pytest 37 passed in the image ([healthmax-final-test-evidence.md](healthmax-final-test-evidence.md)).
Not yet run in GitHub Actions.

## SeaweedFS 4.55 re-pin (2026-11-26)

`chrislusf/seaweedfs:4.55@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9` (`weed version`
4.55 a98c9e271) replaces 4.54. Trivy 0.69.3, all severities: **0 findings** (Alpine 3.24.4 packages and `weed`;
4.54 had 6 MEDIUM, 4 LOW). Validated in the same order as 4.54 (local, synthetic objects only):

| Test | Result |
|---|---|
| Fresh isolated Compose project (own volume, no host port), anonymous probe every 0.5 s for 60 s from container start, 3 fresh starts | **Closed in 3/3**: 352 answers, all 403, 0 open (2-3 probes before the gateway listened) |
| `storage-init` on a fresh 4.55 store | "created"; "authentication enforced; application identity limited to object access in the bucket" |
| Least-privilege probe (invalid key, anonymous, app object put/get/list/presign/delete, app cannot create or delete buckets, app cannot read/write/list/delete in another bucket holding a real object) | **14/14 PASS** |
| Upgrade drill: 4.54 store seeded with 20 objects, same volume restarted on 4.55 | **20/20 verified**, 0 checksum mismatches; `storage-init` "exists" + enforced; least privilege 14/14; no IAM-load or telemetry messages in the log |
| Live dev store, in place (after a volume-level backup) | **23/23 objects verified** against a pre-upgrade checksum snapshot; `storage-init` OK; `/readyz` ok (storage ok); app identity checks PASS; full regression on the upgraded stack (e2e 18/18) |

**New finding SW-1 (Low, capacity; pre-existing, not caused by 4.55):** the live store's volume server has all
**8 of 8** volume slots allocated (`weed server` default `-volume.max=8`; 7 to `healthmax-documents`, 1 to the
default collection). The application's bucket keeps writing into its existing volumes (up to 512 MB each, about
3.5 GB in total), but no new collection can get a volume: a new bucket's first write fails with "No writable volumes
and no free volumes left". The Phase 9.1 note that called this "first-write behaviour of a just-created bucket" was
this condition. On the live store the cross-bucket probe could therefore not place its scratch object (reported as
FAIL in that run; the denials themselves passed, and the isolated stores verified them with a real object).
Recommended: size the store explicitly (`-volume.max=<n>` from the disk budget, or managed object storage in
production) and alert on free volume slots; decision for the operator (disk sizing). Tracked in the register.

## Dependency updates (process)

1. Change a range in `requirements*.txt` / `package.json`, or a digest in a Dockerfile / `docker-compose.yml`, on
   purpose, one area at a time. For a Python pin, edit the exact `name==version` line in the lock.
2. Regenerate the hashes **with a resolver, never by hand**, in the pinned build image so the Python version matches:
   ```
   docker run --rm -v "$PWD/backend:/src" python:3.11-slim@<digest from backend.Dockerfile> sh -c '
     pip install uv==0.9.9 && cd /src &&
     grep -E "^[A-Za-z0-9_.-]+==" requirements.lock > /tmp/in.txt &&
     uv pip compile /tmp/in.txt --generate-hashes --python-version "$(python -c "import platform; print(platform.python_version())")" \
        --python-platform x86_64-unknown-linux-gnu --no-header --no-annotate -o /tmp/out.txt'
   ```
   Check that the resolver changed no version except the one you meant to change (compare the `name==version`
   lines), then put the output under the file's header comment. Do the same for `requirements-dev.lock`.
3. Rebuild without cache, run `pip check`, the full test suite (backend on PostgreSQL and SQLite, ML package,
   frontend, Playwright) and the migration check.
4. Re-run pip-audit (`--require-hashes`), npm audit, Trivy and Gitleaks.
5. Record new exceptions here with a reason and a revisit condition; never suppress a finding without one.

Base images are pinned, so upstream security fixes arrive only through step 1: re-check at least monthly and
whenever a CRITICAL is published for a package in E3–E5.

## Reproduce

```bash
# Python: audit the exact installed set of an image
docker run --rm --entrypoint /opt/venv/bin/pip healthmax-backend:local freeze --all > freeze.txt
pip-audit -r freeze.txt --no-deps --disable-pip
# Frontend
cd frontend && npm audit && npm audit --omit=dev
# Images, configuration, secrets in layers, SBOM
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.69.3 image --scanners vuln healthmax-backend:local
docker run --rm -v "$PWD:/src:ro" aquasec/trivy:0.69.3 config /src/infrastructure/docker
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.69.3 image --format cyclonedx healthmax-backend:local
# Secrets (values redacted)
docker run --rm -v "$PWD:/src:ro" zricethezav/gitleaks:v8.30.1 git /src --staged --redact
docker run --rm -v "$PWD:/src:ro" zricethezav/gitleaks:v8.30.1 dir /src --redact
# Python code
bandit -r backend/app ml/healthmax_ml -x backend/app/tests,ml/healthmax_ml/tests
# Summaries used in this document
cd backend && python -m app.security.trivy_summary ../security-reports/stage9 --detail
```
