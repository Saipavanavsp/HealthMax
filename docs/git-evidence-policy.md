# Git and evidence policy

Adopted for Phase 8 (proposed 2026-11-15; the `.gitignore` change and the external archive need the owner's
approval). Evidence is never deleted: it is either committed, or archived outside git with checksums recorded in
git.

## What goes into git

| Commit | Why |
| --- | --- |
| All source, tests, migrations, configuration, Dockerfiles, `docker-compose*.yml`, `.github/workflows/` | the system itself |
| `.gitignore`, `.gitattributes`, `.gitleaks.toml`, `.dockerignore`, `.env.example` (placeholders only) | build, scanning, line-ending and secret hygiene |
| Lockfiles: `backend/requirements.lock`, `backend/requirements-dev.lock`, `ml/requirements.lock`, `frontend/package-lock.json` | CI and images install from them |
| Model artifacts under `ml/models/artifacts/` (~3 MB, checksummed) | images and CI verify and serve them |
| Fictional test fixtures and the RAG evaluation corpus (PDFs) | tests depend on them; no real data |
| Evaluation reports (`rag_eval/results`, `agent_eval/results`) | results are reported with their draft label status |
| All documentation, including the Phase 7 reports: [phase7-final-security-report.md](phase7-final-security-report.md), [phase7-validation-matrix.md](phase7-validation-matrix.md), [production-readiness-checklist.md](production-readiness-checklist.md), [residual-risk-register.md](residual-risk-register.md), [penetration-testing.md](penetration-testing.md), [supply-chain.md](supply-chain.md), [recovery-testing.md](recovery-testing.md), [regression-testing.md](regression-testing.md), [performance-testing.md](performance-testing.md) | the audit trail |
| Small evidence: `backend/app/security/results/*.json`, `*.csv`, `*.md`; `security-reports/**/README.md`; JUnit XML, logs, package freezes, scanner digests, helper scripts; `security-reports/MANIFEST.sha256` | cited by the reports; under 1 MB in total |

## What stays outside git

| Keep out | Why | Mechanism |
| --- | --- | --- |
| `.env` and any `.env.*` except `.env.example` | real local secrets | already in `.gitignore` |
| Datasets (`ml/datasets/`, incl. the partial UP-Fall download), MLflow runs, embedding cache | licensed or large; fetched by scripts; UP-Fall has no redistribution licence | already in `.gitignore` |
| Build output, caches, virtual environments, `node_modules/`, Playwright `test-results/` and reports | generated; `test-results/` can hold browser session files | already in `.gitignore` |
| Load-test token file `backend/app/security/results/load-tokens.json` | short-lived access tokens | already in `.gitignore` |
| **Raw scanner output** in `security-reports/` (Trivy, CycloneDX SBOMs, pip-audit, npm audit, Bandit, Gitleaks JSON): 62 files, 27.5 MB | size (would dominate the history), includes about 220 third-party maintainer e-mail addresses from package metadata, reproducible from the pinned images and lockfiles | proposed rules below; archived externally |
| `backend/app/security/results/recovery-drill.pdf` | generated input, recreated by the drill | proposed rules below |

### Proposed `.gitignore` rules

Not applied yet. Verified with `git ls-files --others --exclude-standard --exclude-from=<file>` (read-only): with these
rules the first commit adds or updates 446 files (5.6 MB) and 63 files (27.5 MB) stay outside git.

```gitignore
# Raw scanner output: archived outside git (docs/git-evidence-policy.md); READMEs, logs, JUnit XML and
# security-reports/MANIFEST.sha256 are committed.
security-reports/**/trivy-*.json
security-reports/**/*pip-audit*.json
security-reports/**/npm-audit.json
security-reports/**/*bandit.json
security-reports/**/gitleaks-*.json
security-reports/**/*.cdx.json
# Generated input of the recovery drill (recreated on each run)
backend/app/security/results/recovery-drill.pdf
```

## Integrity: `security-reports/MANIFEST.sha256`

- Generated 2026-11-15 before any archiving: **147 files** under `security-reports/` and
  `backend/app/security/results/` (committed and archived files alike).
- SHA-256 of the manifest itself: `910f51fa746ecd58ce1c01ebdaaf7420d6de6004ab7182f3beaa52de38d6be37`.
- Verified with standard tools: `grep -v '^#' security-reports/MANIFEST.sha256 | sha256sum -c -` → 147 OK, 0 failed.
- Anyone holding the archive can prove it is unchanged by running the same command in a checkout with the archive
  restored into place.
- Files created after the manifest (this stage's documents, later evidence) are covered by git history once committed;
  new raw scan output must be added to a new manifest before it is archived.
- **Line endings.** Many evidence files were written on Windows with CRLF line endings, and the manifest hashes those
  exact bytes. Under the repository default (`* text=auto`) git would store them with LF, and 57 of the 84 committed
  manifest entries would then fail `sha256sum -c` in a fresh clone (for example on the Linux CI runner).
  `.gitattributes` therefore marks `security-reports/**` and `backend/app/security/results/**` as `-text`, so git
  stores and checks out evidence byte-for-byte. Verified before the first commit: all 84 staged blobs, exported
  directly from the git object store, pass `sha256sum -c` on Linux; the 63 files kept outside git pass in the working
  copy (147 of 147).

## External archive (to be decided by the owner)

| Field | Value |
| --- | --- |
| Location | **Not yet chosen.** Requirements: private, access-controlled, backed up, not a public repository. Examples: a private object-storage bucket with versioning, or a private release asset in the (private) GitHub repository |
| Contents | the 63 files kept out of git (62 raw scanner files and the drill PDF, which is regenerable), in their `security-reports/...` paths, as one `tar.gz` with its own SHA-256 recorded here |
| Checksums | per-file: `security-reports/MANIFEST.sha256`; archive file: to be recorded on upload |
| Retention (proposed) | keep at least until the independent penetration test and the production-readiness review have closed, and for no less than 3 years; never delete without the owner's written decision |
| Access | project owner and security reviewers only |

Until the archive exists, the files stay where they are in the working copy (ignored, not deleted).

## Rules going forward

1. Never commit secrets, real health data, datasets, tokens, browser session files or database dumps; run Gitleaks on
   the staged set before each commit (`gitleaks git --staged`), and CI scans the history.
2. Commit summaries and small machine-readable results; archive bulky raw scanner output with a manifest.
3. Never delete evidence. Superseded evidence stays in its stage folder; a newer stage gets a new folder.
4. Evaluation labels are changed to `human_reviewed` only by the reviewer, with name and date recorded.
