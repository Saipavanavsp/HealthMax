# Phase 9 integration — Staging verification report

Date: 2026-11-23. Scope: **Git staging only**, as approved by the owner. **No commit, push, pull request or deployment
occurred. No file was deleted, modified or unstaged** by this step, apart from creating this report.

## 1. Pre-staging verification

| Check | Result |
|---|---|
| Branch / HEAD | `main` / `7e31e75`; 0 ahead, 0 behind `origin/main` |
| Repository visibility | `Saipavanavsp/HealthMax`: **PRIVATE**, default branch `main` (authenticated GitHub CLI, read-only) |
| Files already staged | 0 |
| Working tree vs the approved 263-entry manifest | identical: 263 entries, nothing extra or missing, every add/modify/delete status matching |
| Stashes | 0 |

## 2. Staging

Staged with explicit NUL-separated path lists and literal pathspecs:
`git --literal-pathspecs add --pathspec-from-file=<group> --pathspec-file-nul`, once per group. **Not**
`git add .` or `git add -A`.

| Group | Approved | Staged |
|---|---|---|
| 1 Frontend | 91 | 91 |
| 2 Platform and security | 88 | 88 |
| 3 Documentation | 84 | 84 |
| **Total** | **263** | **263** (183 added, 79 modified, 1 deleted) |

The only deletion is `frontend/components/dashboard/health-trends.tsx` (approved).

## 3. Post-staging verification

| Check | Result |
|---|---|
| Staged set vs approved manifest | **exact match**: none extra, none missing, no status mismatch |
| Unstaged modifications after staging | **none** |
| Untracked files after staging | none (before this report was written) |
| Forbidden paths staged (`.env`, keys, backups, dumps, raw scans, SBOMs, datasets, `node_modules`, test output) | **none** |
| `git diff --cached --stat` | 263 files changed, 17,380 insertions(+), 900 deletions(-) |
| `git diff --cached --check` | **exit 2: 1,178 "trailing whitespace" findings, all CR characters of CRLF line endings** in 19 evidence files (3 `security-reports/phase9-*/summary.json`, 16 `backend/app/security/results/phase9/*`). Those paths are `-text` in `.gitattributes` and are stored byte-for-byte so their checksums stay valid (docs/git-evidence-policy.md). **No real trailing spaces or tabs in any file.** See section 4 |
| Gitleaks 8.30.1 `git --staged` (repository config) | **no leaks** (~998 KB of staged patch text) |
| Gitleaks on the exact staged blobs (`git show :<path>` for all 262 non-deleted files, 20.94 MB) | **no leaks** (5.68 MB of text scanned) |
| Staged blobs vs working tree | 0 content differences; 9 differ only by the normal CRLF → LF conversion (`text=auto`) |
| `security-reports/MANIFEST-phase9.sha256`, staged copy | identical to the working copy (SHA-256 `076ea36d50d304ec48d836e131acf8dfde420aafa30faddcc81527eb77d2c0c7`); `sha256sum -c`: **90/90 OK, 0 failed** |

## 4. Deviations and warnings

1. **`git diff --cached --check` reported findings (exit 2).** This is caused entirely by CRLF line endings in
   evidence files that are deliberately stored byte-for-byte, as the already-committed evidence is. It is not a
   content defect, and nothing was changed. **Owner decision requested:** accept as is (recommended: it keeps the
   evidence byte-exact), or ask for those 19 files to be converted to LF and re-staged. That would change their bytes
   and need a re-review.
2. **This report is a new, unstaged file**, created after staging. It is not part of the approved 263. It goes into
   the documentation commit only with the owner's approval.
3. Historical Phase 8/8.1 screenshots show the liver, stomach and kidneys, which Phase 9.4 removed. They are kept as
   dated evidence.

## 5. Status

* Commits: **not created**. Push: **not performed**. Pull request: **not created**. Deployment: **none**.
* The index holds the 263 approved entries; the working tree has no other changes except this report.

## 6. Complete staged file list

`[M]` = modified, `[D]` = deleted; unmarked = added.

### Commit 1 — Frontend (91 files)

- `frontend/`: [M] package.json, [M] playwright.config.ts, playwright.visual.config.ts
- `frontend/app/`: [M] globals.css, [M] layout.tsx, [M] page.tsx
- `frontend/app/(app)/body/`: [M] page.tsx
- `frontend/app/(auth)/`: [M] layout.tsx
- `frontend/components/`: [M] app-shell.tsx, [M] page-header.tsx
- `frontend/components/admin/`: [M] admin-view.tsx, [M] agent-ops-panel.tsx
- `frontend/components/agents/`: [M] approval-panel.tsx, [M] assistant-view.tsx, [M] dashboard-view.tsx, [M] performance-view.tsx, [M] reports-view.tsx, [M] result-view.tsx
- `frontend/components/anatomy/`: [M] anatomy-figure.tsx
- `frontend/components/auth/`: [M] register-form.tsx
- `frontend/components/body-explorer/`: anatomy-layout.ts, anatomy-model.tsx, [M] body-explorer.tsx, [M] body-scene.tsx, camera-commands.tsx, [M] detail-panel.tsx, [M] gpu.ts, [M] organ-dashboard.tsx, [M] organ-scene.tsx, organ-stage.tsx, [M] parts.ts, use-viewer.ts, viewer-controls.tsx
- `frontend/components/care/`: [M] care-view.tsx
- `frontend/components/charts/`: [M] trend-chart.tsx
- `frontend/components/dashboard/`: [M] dashboard-view.tsx, [D] health-trends.tsx, [M] measurements-panel.tsx, [M] today-panel.tsx, vitals-overview.tsx
- `frontend/components/documents/`: [M] document-viewer.tsx, [M] documents-view.tsx, [M] knowledge-view.tsx, [M] search-view.tsx
- `frontend/components/health/`: [M] metric-card.tsx
- `frontend/components/ml/`: [M] activity-view.tsx, [M] anomaly-view.tsx, [M] fall-view.tsx, [M] model-evaluation-view.tsx, [M] model-metrics.tsx, [M] model-performance-view.tsx, [M] shared.tsx
- `frontend/components/monitoring/`: [M] csv-import-panel.tsx, [M] monitoring-view.tsx, [M] trend-panel.tsx
- `frontend/components/notifications/`: [M] notifications-view.tsx
- `frontend/components/providers/`: [M] app-providers.tsx
- `frontend/components/settings/`: [M] profile-form.tsx
- `frontend/components/ui/`: [M] button.tsx, [M] panel.tsx, segmented.tsx, toast.tsx
- `frontend/public/models/`: ATTRIBUTION.txt, body.glb, brain.glb, heart.glb, legs.glb, lungs.glb
- `frontend/scripts/anatomy/`: build-models.mjs
- `frontend/tests/e2e/`: anatomy-no-webgl.spec.ts, anatomy.spec.ts, visual.spec.ts
- `frontend/tests/e2e/__screenshots__/win32/`: dark-dashboard.png, dark-monitoring.png, desktop-assistant.png, desktop-body-explorer.png, desktop-dashboard.png, desktop-documents.png, desktop-monitoring.png, desktop-notifications.png, desktop-reports.png, desktop-settings.png, desktop-sidebar-pinned.png, phone-assistant.png, phone-dashboard.png, phone-drawer.png, phone-monitoring.png, public-login.png, public-register.png
- `frontend/tests/unit/`: anatomy-models.test.ts, [M] ml.test.tsx

### Commit 2 — Platform and security (88 files)

- `./`: [M] .env.example, [M] .gitignore, docker-compose.prod.yml, [M] docker-compose.yml
- `.github/workflows/`: [M] ci.yml, deploy-production.yml, deploy-reusable.yml, deploy-staging.yml, security-rescan.yml
- `backend/app/`: [M] cli.py, [M] main.py
- `backend/app/agents/`: [M] graph.py, [M] runner.py
- `backend/app/agents/tools/`: [M] circuit.py
- `backend/app/core/`: [M] config.py, [M] logging.py, metrics.py
- `backend/app/db/`: [M] session.py
- `backend/app/ml/`: [M] runtime.py
- `backend/app/rag/`: [M] jobs.py, [M] llm.py, [M] retrieval.py
- `backend/app/security/results/phase9/`: load-summary.md, load-u10-resources.csv, load-u10-throttled.json, load-u10_exceptions.csv, load-u10_failures.csv, load-u10_stats.csv, load-u10_stats_history.csv, load-u25-resources.csv, load-u25-throttled.json, load-u25_exceptions.csv, load-u25_failures.csv, load-u25_stats.csv, load-u25_stats_history.csv, load-u50-resources.csv, load-u50-throttled.json, load-u50_exceptions.csv, load-u50_failures.csv, load-u50_stats.csv, load-u50_stats_history.csv
- `backend/app/services/`: [M] rag_service.py
- `backend/app/storage/`: [M] __init__.py
- `backend/app/tests/`: [M] conftest.py, [M] test_ai_safety.py, [M] test_documents_api.py, [M] test_ml_api.py, [M] test_notifications_stream.py, test_phase9_reliability.py, [M] test_privacy.py, [M] test_security_authz.py
- `infrastructure/backup/`: age-recipients.example, backup-offsite.env.example
- `infrastructure/docker/`: backup-tools.Dockerfile, proxy.Dockerfile
- `infrastructure/docker/postgres-roles/`: roles.sql
- `infrastructure/env/`: production.env.example, staging.env.example
- `infrastructure/monitoring/alertmanager/`: alertmanager.yml, email.tmpl, render-config.sh
- `infrastructure/monitoring/grafana/dashboards/`: healthmax-operations.json
- `infrastructure/monitoring/grafana/provisioning/alerting/`: healthmax.yml
- `infrastructure/monitoring/grafana/provisioning/dashboards/`: healthmax.yml
- `infrastructure/monitoring/grafana/provisioning/datasources/`: prometheus.yml
- `infrastructure/monitoring/grafana/provisioning/plugins/`: healthmax.yml
- `infrastructure/monitoring/prometheus/`: prometheus.yml
- `infrastructure/monitoring/prometheus/rules/`: healthmax-alerts.yml
- `infrastructure/monitoring/prometheus/tests/`: healthmax-alerts.test.yml
- `infrastructure/proxy/`: Caddyfile
- `scripts/`: ruff.toml
- `scripts/backup/`: backup.py, hm_ops.py, objects.py, offsite.py, offsite_upload.py
- `scripts/deployment/`: host_check.sh, preflight.py, test_image_signing.py, test_preflight.py, test_verify_image.py, verify_image.py
- `scripts/restore/`: drill.py, restore.py
- `security-reports/`: MANIFEST-phase9.sha256
- `security-reports/phase9-1/`: summary.json
- `security-reports/phase9-2/`: summary.json
- `security-reports/phase9-3/`: summary.json

### Commit 3 — Documentation (84 files)

- `docs/`: nextjs-instant-navigation-fix.md, phase8-1-implementation-report.md, phase8-1-model-assets.md, phase8-1-visual-regression.md, phase8-design-system.md, phase8-implementation-report.md, phase8-ui-audit.md, phase8-visual-regression.md, phase9-1-closure-audit.md, phase9-1-email-validation.md, phase9-1-github-validation.md, phase9-1-grafana-security.md, phase9-1-residual-risk-review.md, phase9-1-staging-readiness-report.md, phase9-1-storage-security.md, phase9-2-security-closure-report.md, phase9-3-blocker-register.md, phase9-3-independent-security-audit.md, phase9-3-staging-readiness.md, phase9-3-test-results.md, phase9-4-encryption-at-rest.md, phase9-4-network-security.md, phase9-4-post-deployment-validation.md, phase9-4-production-separation.md, phase9-4-staging-audit.md, phase9-4-staging-backup-validation.md, phase9-4-staging-deployment-report.md, phase9-4-staging-email-validation.md, phase9-4-staging-environment.md, phase9-4-staging-performance.md, phase9-4-staging-readiness-report.md, phase9-backup-restore.md, phase9-deployment-guide.md, phase9-github-environments.md, phase9-infrastructure-audit.md, phase9-integration-git-report.md, phase9-observability.md, phase9-performance-report.md, phase9-production-architecture.md, phase9-production-readiness-report.md, phase9-security-review.md, [M] production-readiness-checklist.md, [M] residual-risk-register.md
- `docs/phase8-1-screenshots/`: 01-dashboard-desktop.png, body-back.png, body-front-dark.png, body-front.png, body-heart-selected.png, body-kidneys-selected-back.png, body-legs-selected.png, body-list-view.png, organ-brain.png, organ-heart.png, organ-kidneys.png, organ-legs.png, organ-liver.png, organ-lungs.png, organ-stomach.png, phone-390-body-lungs.png, phone-390-body.png, phone-390-dashboard.png, state-error.png, state-loading.png, state-missing-file.png, state-no-webgl.png, tablet-1024-body-lungs.png, tablet-1024-body.png, tablet-1024-dashboard.png, tablet-768-body-lungs.png, tablet-768-body.png, tablet-768-dashboard.png
- `docs/phase8-screenshots/`: 01-dashboard.png, 02-body-explorer.png, 03-organ-heart.png, 04-organ-kidneys-no-data.png, 05-monitoring.png, 06-assistant-conversation.png, 07-documents.png, 08-reports.png, 09-notifications.png, 10-dashboard-dark.png, 11-phone-dashboard.png, 12-phone-navigation.png, 13-phone-monitoring.png
