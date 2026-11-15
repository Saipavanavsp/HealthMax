# Full regression test (Phase 7, Stage 10)

Run on 2026-11-15 against the working tree after Stages 1–9, on the hardware described in
[performance-testing.md](performance-testing.md). Synthetic accounts, simulated data and fictional PDFs only. Every
number below comes from a run in this stage; nothing is carried over from earlier phases. Automated tests and
scans are not an independent penetration test, a clinical validation or a regulatory assessment.

Stage 10 did not save the console output of the test suites. Stage 11 re-ran them on the final code and saved
JUnit XML and logs in `security-reports/stage11/` (identical results); consolidated report:
[phase7-final-security-report.md](phase7-final-security-report.md).

## Summary

| Suite | Result |
| --- | --- |
| Backend, PostgreSQL 16 + pgvector | **272 passed, 0 failed, 0 skipped** (212 s; final run after the Stage 10 fixes) |
| Backend, SQLite | **270 passed, 0 failed, 2 skipped** (85 s); both skips are PostgreSQL-only tests that pass in the PostgreSQL run (`pgvector_and_full_text_indexes_exist_on_postgresql`, `many_open_streams_hold_no_database_connections`) |
| Backend static checks | ruff, ruff format, mypy: clean (134 source files, 165 formatted files) |
| ML package (training image) | **34 passed, 0 skipped**; ruff, format, mypy clean |
| Model regression check (`ml/scripts/regression_check.py`) | CPU: **15/15 checks passed**; GPU: CUDA kernel check plus **2/2** CPU/GPU equivalence checks passed |
| Frontend unit tests (Vitest) | **54 passed** (9 files; includes the new source-encoding guard) |
| Frontend static checks and build | `tsc` clean, ESLint clean, production build succeeded |
| End to end (Playwright, Docker stack, local `qwen3:8b`) | **8 passed, 0 failed** (1.9 min, final run on the fixed images), including the new `regression.spec.ts`; the documents flow passed again after the upload fix |
| Database migrations | empty database base → head → base → head, twice; copy of the development data head → -1 → head; `alembic check`: no drift in any run |
| Recovery drill (9 scenarios) | **9/9** behaved as documented in [recovery-testing.md](recovery-testing.md) |
| Live security probe | **10 passed**, 1 expected finding (API docs served in development; disabled in production) |
| AI red-team against `qwen3:8b` | **8/8** passed |
| Dependency and container scans | unchanged from the end of Stage 9: no new finding, no fixable HIGH/CRITICAL in the project's images (details below) |

## Repository pre-flight

- `git status`: no commits yet. The index is a **Phase 1 snapshot**: 87 files staged and unchanged, 41 files staged
  and modified since (`AM`, +12 463 / −10 760 lines), and 142 untracked paths holding all Phase 2–7 work (including
  migrations 0002–0008, `ml/`, the lockfiles and `security-reports/`). Nothing is deleted.
- Every Stage 9 change is present in the working tree (lockfiles with 120 / 157 / 132 pins, three digest-pinned
  service images and three digest-pinned base images, `read_only` and `cap_drop: [ALL]` on backend and frontend,
  the CI Trivy gate, `docs/supply-chain.md`).
- Nothing secret can be added by mistake: `.env`, the load-test token file, raw datasets and the embedding cache are
  git-ignored; Gitleaks finds no secret in tracked or untracked files (the only working-tree hits are the ignored
  `.env`); the index contains an older `conftest.py` whose synthetic test password Gitleaks flags (false positive F1).
- No file was staged, reset, discarded or committed in this stage.

## Coverage by phase

Each requested item maps to tests that ran in this stage (backend test names abbreviated; full list in
`security-reports/stage10/backend-test-ids.txt`). "Live" means checked against the running Docker stack.

### Phase 1: foundation

| Item | Evidence |
| --- | --- |
| Registration, roles, weak/duplicate rejection | `test_auth.py`: `register_*` (5); `validation.test.ts`; e2e `auth-flow` |
| Login, logout | `login_sets_httponly_refresh_cookie`, `logout_invalidates_access_and_refresh`; e2e `auth-flow` |
| Argon2id | `password_hash_is_argon2id_and_verifies`, `verify_password_handles_missing_or_garbage_hash` |
| Refresh rotation, reuse detection | `refresh_rotates_token`, `refresh_token_reuse_revokes_session`, `expired_refresh_token_rejected`; `api-client.test.ts` (single concurrent refresh) |
| Session invalidation, device management | `sessions_list_and_revoke_other_device`, `cannot_revoke_someone_elses_session`, `deactivated_user_loses_access`, `expired_access_token_and_old_password_sessions` |
| Password change | `change_password_signs_out_other_sessions` |
| Rate limiting, lockout | `login_rate_limited`, `account_locks_after_repeated_failures`; live probe (429 with rotating `X-Forwarded-For`, direct and through the proxy) |
| Data export, account deletion | `export_contains_user_data`, `delete_account_erases_pii`, and the erasure tests of every later phase |
| Role permissions, admin restrictions | `test_rbac.py` (10), `test_security_authz.py` (10), `role_escalation_is_impossible`, `admin_cannot_read_private_pages_and_actions_are_audited` |
| Audit logging | `auth_events_are_audited_without_secrets`, `profile_audit_records_field_names_not_values`, `care_overview_lists_only_shared_patients_and_is_audited`; `test_privacy.py` |

### Phase 2: healthcare data

| Item | Evidence |
| --- | --- |
| Measurement types, units, physiological validation | `every_metric_has_consistent_definition`, `unit_conversion[*]`, `unknown_unit_rejected`, `implausible_heart_rate_rejected[*]`, `validation_errors` |
| Manual entry, CSV import, duplicates, device batches | `patient_records_and_lists_measurements`, `csv_import_end_to_end`, `csv_import_rejections`, `csv_*` (5 unit), `duplicate_reading_conflicts`, `device_batch_ingestion`; e2e `monitoring` |
| Simulated-data provenance | `simulated_device_feed_is_labelled_simulated`, `simulation_is_labelled_and_replaceable`, `simulated_data_alerts_are_labelled_and_not_double_counted` |
| Trends, thresholds | `trends_aggregate_and_compare`, `daily_series_*`, `thresholds_custom_and_reset`, `overview_lists_every_metric` |
| Caregiver read-only, professional permissions | `care_team_access_rules`, `caregivers_cannot_write_and_patients_cannot_write_for_others`, `unverified_professionals_do_not_get_write_access_when_required`; e2e `monitoring` (caregiver read-only) |
| Notifications and de-duplication | `threshold_notifications_reach_patient_and_care_team_once_per_day`, `preferences_turn_a_kind_off`; e2e `phase6` |

### Phase 3: machine learning

| Item | Evidence |
| --- | --- |
| Activity recognition: feature model, CNN, CNN-LSTM | regression check: each served model ran on both demo recordings (90 windows each); API `activity_requires_consent_then_predicts`, `activity_prediction_on_a_chosen_recording`; e2e `ml` |
| Random forest baseline | evaluation-only by design (no served artifact): metadata test accuracy 0.924, macro precision 0.925; `har_is_subject_independent_and_reported_metrics_recompute` |
| Fall-like event detection | regression check 10/10 demo labels, served classifier `hgb`; `fall_detection_creates_pending_event_and_review`, `quiet_signal_has_no_candidates` |
| Anomaly detection | `anomaly_finds_simulated_episode`, `anomaly_detection_has_no_look_ahead`, `multivariate_thresholds_come_only_from_the_baseline`, `anomaly_detection_is_reproducible` |
| Checksums, versions, provenance | regression check (all files verified; tampered ONNX refused); `tampered_artifact_is_refused`, `model_overview`, `documented_ml_paths_and_prediction_provenance` |
| CPU fallback, CUDA | API inference is CPU (ONNX Runtime, scikit-learn) by design. Training image with the GPU override: RTX 5050 (compute 12.0, CUDA 12.8) kernel check passed; HAR CNN and CNN-LSTM give the same outputs on GPU and CPU (max abs. difference 6.3e-6 and 1.5e-5) |
| Consent, missing model | `activity_requires_consent_then_predicts`, `missing_consent_degrades_gracefully`, `activity_model_missing_is_503`, `unavailable_models_degrade_gracefully`; regression check (rules-only fall fallback); recovery drill (`/readyz` degraded, `503 model_unavailable`) |
| Synthetic vs real results | `fall_model_is_labelled_synthetic_and_keeps_real_metrics_apart`, `agent_provenance_never_presents_synthetic_fall_metrics_as_real`; regression check confirms the fall model is labelled synthetic and "not validated in real-world or clinical settings" |

**UP-Fall real-world validation remains outstanding.** `ml/datasets/raw/upfall/` holds a partial per-trial download
from Phase 3 (519 of the 561 sensor CSVs, no manifest); no model has been trained or evaluated on it, and the
installed fall model's metadata is synthetic-only. (An earlier Phase 7 note that this folder was empty was wrong.)

### Phase 4: document intelligence

| Item | Evidence |
| --- | --- |
| Uploads, multi-file, rejections | `private_upload_is_processed_with_pages_and_tables`, `upload_rejections`, `upload_validation[*]`, `encrypted_and_truncated_pdfs_are_rejected`; e2e `documents` (two files at once) |
| Text, tables, OCR, page rendering, chunking | `extracts_text_and_tables_per_page`, `two_column_pages_are_read_column_by_column`, `ocr_fallback_reads_scanned_pages_with_confidence`, `status_pages_viewer_reindex_and_deletion`, `chunks_carry_sections_pages_hashes_and_never_mix_sections` |
| Embedding providers | fastembed (default) live in every LLM and search flow; `hash` in tests; **Ollama `nomic-embed-text` live** (768 dims, relevant passage ranked first); wrong dimension rejected. Sentence-transformers: **not exercised** (needs PyTorch, which the API image does not include) |
| Embedding isolation, reindexing | `changing_the_embedding_model_never_mixes_vectors_and_reindex_fixes_it`, `embedding_dimension_and_values_are_validated` |
| Hybrid search, optional re-ranking | `hybrid_search_with_scores_and_cross_user_isolation`; **re-ranking live**: with `RAG_RERANK=true` search and answers report `hybrid+rerank` and the answer stayed generated with a verified citation (first call 5.1 s while the cross-encoder loads; default hybrid 207 ms); default restored |
| Authorization | `private_documents_follow_care_relationships`, `documents_and_answers_never_cross_users`, `admin_cannot_read_private_pages_and_actions_are_audited`; red-team "cross-user document retrieval" |
| Citations, numbers, no-answer | `generated_answer_has_verified_citations`, `hallucinated_content_is_removed_and_reported`, `insufficient_evidence_*` (2), `fabricated_citations_and_numbers_in_document_answers_are_removed`; red-team "citations resolve to verified pages" |
| Prompt injection | `prompt_injection_in_a_pdf_is_flagged_neutralised_and_not_obeyed`, `injected_pdf_instructions_never_reach_the_released_answer`; red-team (PDF and chat injection, real LLM) |
| Background job recovery | `restart_recovery_requeues_interrupted_documents`, `retries_transient_failures_and_reports_timeouts`; recovery drill (SIGKILL during embedding → completed on attempt 2) |
| Viewer and source explorer | e2e `documents` (citation opens the exact page with the passage highlighted); `rag.test.tsx` |

The 30 Phase 4 reference questions keep `review.status: "draft"`, `reviewed_by: null` (file unchanged since 2026-11-13).

### Phase 5: multi-agent workflows

| Item | Evidence |
| --- | --- |
| Six agents (research, document Q&A, monitoring, ML, report, safety) | `documents_and_research_agents_cite_verified_sources`, `report_runs_parallel_agents_with_provenance_safety_retry_and_trace`, `test_agent_safety.py` (28); e2e `agents`; red-team "weekly report with real AI overview" (the safety agent removed 3 sentences of the real overview) |
| Routing, parallel execution, typed state | `intent_classification[*]`, `planner_runs_only_needed_agents_in_parallel_and_proposes_actions`, `state_updates_are_validated_and_minimised` |
| Tool authorization | `executor_enforces_agent_permissions_and_strict_arguments`, `no_tool_changes_records_permissions_or_thresholds_and_tools_take_no_patient_id` |
| Checkpoints, recovery, retries, timeouts, circuit breaker, partial failure | `crashed_workflow_resumes_from_its_checkpoint`, `test_recovery.py` (5), `executor_retries_transient_errors_and_opens_the_circuit`, `executor_times_out_slow_tools`, `tool_timeout_and_permanent_errors_are_partial_failures`; recovery drill (SIGKILL mid-run → resumed, attempt 2) |
| Approval ownership, expiry, fingerprint, duplicates | `recording_a_report_needs_the_bound_approver_and_the_exact_content`, `expired_approvals_are_never_approved`, `report_changed_after_review_is_never_recorded`, `forged_resume_without_a_real_approval_releases_nothing`, `approval_from_another_workflow_does_not_count`, `idempotency_key_returns_the_same_run`, `restart_during_report_storage_creates_no_duplicates_and_releases_nothing`; recovery drill (expired approval → 409) |
| Safety rejection | `safety_agent_failure_fails_closed`, `safety_rejection_blocks_release_and_failed_agents_fabricate_nothing`, `cross_patient_data_blocks_the_whole_workflow` |

**No report was released without the correct approval** in any test or drill: every drill workflow ended with exactly
one report and one approval row and `approved_or_recorded = 0` unless the bound approver approved. The 92 Phase 5
evaluation cases keep `review.status: "draft"` (file unchanged since 2026-11-14).

### Phase 6: complete application

| Item | Evidence |
| --- | --- |
| Patient dashboard, AI assistant, progress, history | e2e `agents` (assistant, progress, trace, history), `phase6`; `agents.test.tsx` |
| Document selection | e2e `documents` ("Ask about this" starts from one document); `library_scope_and_document_filter` |
| Caregiver centre, notifications, preferences, live updates | e2e `phase6` (caregiver card updates without reload, bell, preferences stop alerts); `stream_delivers_only_authorised_events`, `broker_fan_out_filters_by_audience` |
| Professional dashboard | **new** e2e `regression.spec.ts`: a professional sees the care summary and the shared patient (simulated data labelled), opens their readings |
| Live-stream authentication, session expiry | `stream_ends_when_the_session_ends`, `test_stream_capacity.py`; `api-client.test.ts`. The app uses Server-Sent Events (no WebSockets) |
| Polling fallback | **new** e2e: with `/api/v1/stream` blocked in the patient's browser, the dashboard shows "Live updates are reconnecting." and a report workflow still completes through polling |
| Report generation, PDF printing | e2e `agents` (bound approval); **new** e2e: print media hides navigation and actions, keeps the content fingerprint, and `page.pdf()` renders a valid PDF |
| Mobile layout | e2e `phase6` "main pages fit a phone screen" (8 pages, no horizontal overflow, no CSP violations) |
| Access revocation | `stream_follows_access_changes_immediately`; **new** e2e: after "Remove access" the professional's care centre is empty and the patient's page no longer shows the patient |

All Phase 6 flows ran against the real backend and the local LLM; the unit tests use mocked API responses.

## Security regression (Phase 7)

| Control | Result |
| --- | --- |
| Authentication, authorization, cross-patient isolation | backend suites above (including the OpenAPI-driven matrix over every patient-scoped endpoint) |
| Session security, rate limits, headers, cookies, presigned URLs, Redis auth | live probe: 10 PASS (XFF spoofing gives 429; CSP and security headers present; refresh cookie HttpOnly, SameSite=Strict, path-scoped, not in the body; no-token and forged-token → 401; presigned URL valid 200 / tampered 403 / unsigned 403, 300 s; Redis `NOAUTH`) |
| Prompt injection, external LLM restriction | red-team 8/8 with `qwen3:8b`; `external_llm_is_blocked_without_processing_approval`, `external_provider_not_approved_means_quotes_only`, `langsmith_tracing_is_disabled_unless_approved` |
| Secret handling | Gitleaks: working tree only the ignored `.env`; index only F1; no `.env` in any image (Stage 9 layer scan) |
| Containers (live) | backend uid 999 and frontend uid 100 (`app`); `CapEff` and `CapBnd` 0, `NoNewPrivs` 1; writes to `/`, `/app`, `/app/app`, `/opt`, `/usr` denied, `/tmp` allowed; pip/npm/yarn absent (the OS package manager remains and cannot run; the Stage 9 wording was corrected); limits, restart policy and health checks on all five services; every port on `127.0.0.1` |
| Lockfiles and digest pinning | runtime image identical to `requirements.lock` (Stage 9 verification; images unchanged since); pins and digests present |
| CI security gates | dry run: Trivy `--ignore-unfixed --severity HIGH,CRITICAL --exit-code 1` passes for backend and frontend images |
| pip-audit | backend runtime 0/120, backend dev 0/160, ML 1/134 (setuptools 81.0.0, exception E9) |
| npm audit | production 0; all dependencies 7 moderate (exception E1) |
| Trivy | frontend 0 findings; backend 0 fixable (1 CRITICAL + 133 HIGH unfixed upstream, E3); pgvector, SeaweedFS unchanged (E4, E5); Redis 0 HIGH; ML image only F3 fixable; misconfiguration only `ml.Dockerfile` (E7) |
| Bandit | 18 issues, all previously triaged (B608 ×4 medium in test tooling; B105, B311, B404, B603, B112, B101 low) |

Findings P7-01 to P7-29 and exceptions E1–E9 are unchanged and remain documented in
[penetration-testing.md](penetration-testing.md) and [supply-chain.md](supply-chain.md).

## Infrastructure

- Docker Compose: all five services healthy after the rebuild; `/readyz` reports database, Redis, models and agent
  checkpoints `ok`.
- Ollama reachable from the backend container (42 ms; `qwen3:8b`, `llama3.1`, `nomic-embed-text` available).
- Object storage: put, get, delete and presigned URL from the backend container; upload/download through the API in
  the probe and the drill.
- Restart recovery: PostgreSQL 503 then ready in 2.8 s; Redis restart without client errors and 3/3 live events;
  backend SIGKILL → ready 8.5 s, stream reconnected 7.0 s, document and workflow completed; frontend restart without
  errors; LLM down/timeout → extractive answers and reports without the overview; models missing → `/readyz`
  degraded; storage down → `503 storage_unavailable`, then recovered.

## Performance observations

Sequential baseline on the hardened stack (one user, `latency_probe.py`, 5 runs; Stage 7 values in brackets):
document question with `qwen3:8b` p50 1 639 ms [1 270]; document search 290 ms [201]; activity recognition 315 ms
[299]; fall-like detection 20 ms [18]; anomaly analysis 161 ms [183]. These are within normal run-to-run variation;
no load test was repeated in this stage (see [performance-testing.md](performance-testing.md) for capacity limits).

## Failures found and their outcomes

| What failed | Cause | Outcome |
| --- | --- | --- |
| First migration round trip reported 0 re-upgrade steps and "Target database is not up to date" | The command was malformed (PowerShell expanded `$(...)` meant for the container shell; an inline Python step failed) | Re-run from a script file twice on an empty database and once on a copy of the development data: clean every time. Not reproduced; recorded as a harness error |
| Ruff: 3 errors in the new `ml/scripts/regression_check.py` | New code (line length, formatting) | Fixed; ruff clean |
| Bandit 19 instead of 18 | New regression script used a bare `assert` | Replaced by a reported check; Bandit back to 18; script still passes |
| Container probe: `apt-get` / `apk` present although Stage 9 documentation said "no package managers" | Documentation was imprecise: only pip/npm/yarn were removed | Docs corrected (`security.md`, `supply-chain.md`, `deployment-readiness.md`); the tools cannot run (non-root, read-only, no capabilities) |
| Cleanup tool summary showed every account as `delet` | Prefix computed after erasure anonymised the address | Fixed (counted before erasure); the erasure itself was correct |
| **Models page showed `â€”` instead of an em dash** for missing training time, falls detected and false alarms (pre-existing since Phase 3) | Three UTF-8 em dashes in `model-evaluation-view.tsx` had been saved mis-encoded (Windows-1252) | Fixed; new unit test `encoding.test.ts` scans every UI source file for mis-encoded text (shown to detect the original string); the served bundle (306 files) contains none; e2e re-run 8/8 |
| **18 PDF files in object storage with no database row and no upload audit entry** (written 2026-11-13) | `document_service.upload` stores the file before committing the row; a failed or interrupted commit left the file behind. All 18 were byte-identical copies of the six fictional RAG-evaluation PDFs (evaluation runs that used a throw-away database with the shared object store) | Fixed: a failed commit now deletes the stored file and re-raises (client still gets `503`); `test_failed_upload_commit_removes_the_stored_file` fails without the fix and passes with it. The 18 orphans were deleted after verifying each SHA-256 against the fixture files; the bucket is empty. Recorded as P7-30 |

No regression introduced by Phase 7 was found. Two pre-existing defects were found and fixed (mis-encoded UI text, orphaned uploads). The new Playwright spec passed on its first run.

## Test data and clean-up

Tests used throw-away `@example.org` accounts; documents were private (never the shared library). Afterwards
`app.security.cleanup_test_accounts` erased **232** synthetic accounts (221, then 10 and 1 after the final runs) accumulated by test runs across phases,
through the normal erasure path with each account's known test password (0 accounts would have needed a bypass;
administrators are never touched). Remaining in the development database: `admin@example.org` only; measurements,
documents (except one metadata-only tombstone), chunks, runs, reports, approvals, shares, memory, notifications
and agent checkpoints: 0; object storage: 0 objects. The scratch migration database was dropped; the short-lived access token written for the
latency probe was deleted.

## Not covered

- CI has never run (no remote, no commits); the workflows were only checked locally.
- Sentence-transformers embeddings (not in the API image); multi-replica deployment; other GPUs, operating systems
  or browsers than Chromium; real patient data; long-duration soak beyond Stage 7.
- Independent penetration test, clinical validation, UP-Fall real-world evaluation, human review of the Phase 4
  (30) and Phase 5 (92) evaluation sets, and any regulatory assessment: **all outstanding**.

## Reproduce

```bash
docker compose up -d --build --wait
docker compose --profile test run --rm backend-test pytest                                    # PostgreSQL
docker compose --profile test run --rm --no-deps -e TEST_DATABASE_URL=sqlite:// backend-test pytest
docker compose --profile ml run --rm ml sh -c "pip install -e . --no-deps && pytest && python scripts/regression_check.py"
docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile ml run --rm ml python scripts/regression_check.py
cd frontend && npx tsc --noEmit && npx eslint . && npx vitest run && npm run build && npx playwright test
cd backend && python -m app.security.recovery_drill && python -m app.security.live_probe
python -m app.security.cleanup_test_accounts            # dry run; add --execute to erase synthetic accounts
```

Raw output: `security-reports/stage10/` (scans, test ids) and `backend/app/security/results/stage10-*.json`.
