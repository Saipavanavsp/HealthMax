# API and data inventory (generated)

Generated 2026-11-25 from the application itself (`create_app().openapi()` and `Base.metadata`) at the working tree that follows commit `6a0a231`, including the P7-10 and P7-19/23 changes. Regenerate before a review; do not edit by hand. `/metrics` is excluded from the schema (bearer-token protected; 404 at the public proxy) and `/api/v1/stream` is Server-Sent Events with bearer authentication.

## API inventory (114 operations, generated from the OpenAPI schema)

| Method | Path | Authentication | Area |
|---|---|---|---|
| GET | `/api/v1/activity/history` | bearer | activity recognition |
| GET | `/api/v1/activity/history/{prediction_id}` | bearer | activity recognition |
| POST | `/api/v1/activity/predict` | bearer | activity recognition |
| GET | `/api/v1/activity/samples` | bearer | activity recognition |
| GET | `/api/v1/activity/samples/{recording_id}` | bearer | activity recognition |
| GET | `/api/v1/admin/agents/metrics` | bearer | admin |
| POST | `/api/v1/admin/agents/retention` | bearer | admin |
| GET | `/api/v1/admin/agents/runs` | bearer | admin |
| GET | `/api/v1/admin/agents/runs/{run_id}/trace` | bearer | admin |
| GET | `/api/v1/admin/audit-logs` | bearer | admin |
| GET | `/api/v1/admin/stats` | bearer | admin |
| GET | `/api/v1/admin/users` | bearer | admin |
| PATCH | `/api/v1/admin/users/{user_id}` | bearer | admin |
| GET | `/api/v1/agents/approvals/pending` | bearer | agents |
| GET | `/api/v1/agents/available` | bearer | agents |
| GET | `/api/v1/agents/conversations` | bearer | agents |
| GET | `/api/v1/agents/graph` | bearer | agents |
| DELETE | `/api/v1/agents/memory` | bearer | agents |
| GET | `/api/v1/agents/memory` | bearer | agents |
| GET | `/api/v1/agents/metrics` | bearer | agents |
| GET | `/api/v1/agents/reports` | bearer | agents |
| GET | `/api/v1/agents/reports/{report_id}` | bearer | agents |
| GET | `/api/v1/agents/reports/{report_id}/export` | bearer | agents |
| DELETE | `/api/v1/agents/reports/{report_id}/shares/{share_id}` | bearer | agents |
| POST | `/api/v1/agents/run` | bearer | agents |
| GET | `/api/v1/agents/runs` | bearer | agents |
| GET | `/api/v1/agents/runs/{run_id}` | bearer | agents |
| POST | `/api/v1/agents/runs/{run_id}/approval` | bearer | agents |
| POST | `/api/v1/agents/runs/{run_id}/approve` | bearer | agents |
| POST | `/api/v1/agents/runs/{run_id}/cancel` | bearer | agents |
| POST | `/api/v1/agents/runs/{run_id}/reject` | bearer | agents |
| POST | `/api/v1/agents/runs/{run_id}/resume` | bearer | agents |
| GET | `/api/v1/agents/runs/{run_id}/status` | bearer | agents |
| GET | `/api/v1/agents/runs/{run_id}/trace` | bearer | agents |
| POST | `/api/v1/anomaly/analyze` | bearer | anomaly detection |
| GET | `/api/v1/anomaly/history` | bearer | anomaly detection |
| GET | `/api/v1/anomaly/runs/{run_id}` | bearer | anomaly detection |
| POST | `/api/v1/auth/login` | public | auth |
| POST | `/api/v1/auth/logout` | public | auth |
| POST | `/api/v1/auth/password-reset/confirm` | public | auth |
| POST | `/api/v1/auth/password-reset/request` | public | auth |
| POST | `/api/v1/auth/refresh` | public | auth |
| POST | `/api/v1/auth/register` | public | auth |
| GET | `/api/v1/auth/sessions` | bearer | auth |
| DELETE | `/api/v1/auth/sessions/{session_id}` | bearer | auth |
| POST | `/api/v1/auth/verify-email/confirm` | public | auth |
| POST | `/api/v1/auth/verify-email/request` | public | auth |
| GET | `/api/v1/care/overview` | bearer | care |
| GET | `/api/v1/dashboard/summary` | bearer | dashboard |
| GET | `/api/v1/documents` | bearer | documents |
| POST | `/api/v1/documents/upload` | bearer | documents |
| DELETE | `/api/v1/documents/{document_id}` | bearer | documents |
| GET | `/api/v1/documents/{document_id}` | bearer | documents |
| GET | `/api/v1/documents/{document_id}/download` | bearer | documents |
| GET | `/api/v1/documents/{document_id}/file` | bearer | documents |
| GET | `/api/v1/documents/{document_id}/pages/{page_number}` | bearer | documents |
| GET | `/api/v1/documents/{document_id}/pages/{page_number}/image` | bearer | documents |
| POST | `/api/v1/documents/{document_id}/reindex` | bearer | documents |
| GET | `/api/v1/documents/{document_id}/status` | bearer | documents |
| GET | `/api/v1/fall-detection/events` | bearer | fall-like event detection |
| POST | `/api/v1/fall-detection/events/{event_id}/review` | bearer | fall-like event detection |
| POST | `/api/v1/fall-detection/predict` | bearer | fall-like event detection |
| GET | `/api/v1/fall-detection/samples` | bearer | fall-like event detection |
| GET | `/api/v1/fall-detection/samples/{recording_id}` | bearer | fall-like event detection |
| GET | `/api/v1/fall-detection/settings` | bearer | fall-like event detection |
| PUT | `/api/v1/fall-detection/settings` | bearer | fall-like event detection |
| GET | `/api/v1/health/imports` | bearer | health monitoring |
| GET | `/api/v1/health/measurements` | bearer | health monitoring |
| POST | `/api/v1/health/measurements` | bearer | health monitoring |
| POST | `/api/v1/health/measurements/batch` | bearer | health monitoring |
| POST | `/api/v1/health/measurements/import` | bearer | health monitoring |
| GET | `/api/v1/health/measurements/import/template` | bearer | health monitoring |
| DELETE | `/api/v1/health/measurements/{measurement_id}` | bearer | health monitoring |
| GET | `/api/v1/health/metrics` | bearer | health monitoring |
| GET | `/api/v1/health/overview` | bearer | health monitoring |
| DELETE | `/api/v1/health/simulate` | bearer | health monitoring |
| POST | `/api/v1/health/simulate` | bearer | health monitoring |
| GET | `/api/v1/health/thresholds` | bearer | health monitoring |
| PUT | `/api/v1/health/thresholds` | bearer | health monitoring |
| DELETE | `/api/v1/health/thresholds/{metric_type}` | bearer | health monitoring |
| GET | `/api/v1/health/trends` | bearer | health monitoring |
| POST | `/api/v1/ml/activity/predict` | bearer | models |
| POST | `/api/v1/ml/anomaly/analyze` | bearer | models |
| GET | `/api/v1/ml/anomaly/history` | bearer | models |
| GET | `/api/v1/ml/evaluations` | bearer | models |
| POST | `/api/v1/ml/fall/predict` | bearer | models |
| GET | `/api/v1/ml/models` | bearer | models |
| GET | `/api/v1/ml/models/{model_id}` | bearer | models |
| GET | `/api/v1/notifications` | bearer | notifications |
| GET | `/api/v1/notifications/preferences` | bearer | notifications |
| PUT | `/api/v1/notifications/preferences` | bearer | notifications |
| POST | `/api/v1/notifications/read-all` | bearer | notifications |
| GET | `/api/v1/notifications/unread-count` | bearer | notifications |
| POST | `/api/v1/notifications/{notification_id}/read` | bearer | notifications |
| POST | `/api/v1/notifications/{notification_id}/unread` | bearer | notifications |
| GET | `/api/v1/patients` | bearer | users |
| GET | `/api/v1/patients/{patient_id}` | bearer | users |
| GET | `/api/v1/rag/history` | bearer | document Q&A (RAG) |
| GET | `/api/v1/rag/history/{query_id}` | bearer | document Q&A (RAG) |
| GET | `/api/v1/rag/options` | bearer | document Q&A (RAG) |
| POST | `/api/v1/rag/query` | bearer | document Q&A (RAG) |
| POST | `/api/v1/rag/search` | bearer | document Q&A (RAG) |
| GET | `/api/v1/rag/sources/{source_id}` | bearer | document Q&A (RAG) |
| GET | `/api/v1/stream` | bearer | stream |
| DELETE | `/api/v1/users/me` | bearer | users |
| GET | `/api/v1/users/me` | bearer | users |
| PATCH | `/api/v1/users/me` | bearer | users |
| GET | `/api/v1/users/me/care-team` | bearer | users |
| POST | `/api/v1/users/me/care-team` | bearer | users |
| DELETE | `/api/v1/users/me/care-team/{relationship_id}` | bearer | users |
| GET | `/api/v1/users/me/export` | bearer | users |
| POST | `/api/v1/users/me/password` | bearer | users |
| GET | `/healthz` | public | system |
| GET | `/readyz` | public | system |

## Data inventory (30 tables)

| Table | Columns |
|---|---|
| `account_tokens` | id, user_id, purpose, token_hash, email_hash, created_at, expires_at, used_at |
| `activity_predictions` | id, patient_id, recorded_at, duration_s, source, model_version, model_variant, dominant_activity, summary, windows, created_by_id, created_at |
| `agent_approvals` | id, run_id, action, approver_user_id, patient_id, recipient_user_id, report_id, data_hash, sensitivity, reason, reasons, status, requested_at, expires_at, decided_by_id, decided_at, note |
| `agent_evaluation_results` | id, evaluation_id, suite, case_id, passed, expected, observed, metrics, labels_status, created_at |
| `agent_memories` | id, user_id, patient_id, run_id, kind, content, created_at |
| `agent_report_shares` | id, report_id, patient_id, recipient_id, shared_by_id, approval_id, created_at, revoked_at |
| `agent_reports` | id, run_id, patient_id, created_by_id, report_type, period_start, period_end, status, title, content, content_hash, created_at, recorded_at |
| `agent_run_events` | id, run_id, seq, agent, kind, name, status, attempt, started_at, finished_at, duration_ms, error_type, input_tokens, output_tokens, detail |
| `agent_runs` | id, requested_by_id, patient_id, conversation_id, task, request, question, intent, report_type, period_start, period_end, options, status, route, authorization_status, consent_status, result, safety, safety_outcome, human_approval_status, error_code, error, request_id, idempotency_key, request_hash, llm_provider, llm_model, input_tokens, output_tokens, memory_used, cancel_requested, attempts, retry_count, created_at, updated_at, started_at, finished_at, duration_ms, lease_owner, lease_expires_at |
| `agent_tool_executions` | id, run_id, seq, agent, tool, status, attempt, started_at, finished_at, duration_ms, error_type, input_tokens, output_tokens, arguments, result_summary |
| `anomaly_findings` | id, run_id, patient_id, day, confidence, severity, methods_flagged, robust_z_max, deviations |
| `anomaly_runs` | id, patient_id, requested_by_id, created_at, analysis_start, analysis_end, baseline_start, baseline_end, baseline_days, flagged_days, includes_simulated, ml_consent, report |
| `audit_logs` | id, created_at, actor_id, action, resource_type, resource_id, status, ip_address, user_agent, request_id, details |
| `care_relationships` | id, patient_id, member_id, relationship_type, status, created_at, revoked_at |
| `chunk_embeddings` | chunk_id, model, document_id, dim, embedding, created_at |
| `document_chunks` | id, document_id, owner_id, chunk_index, page, page_end, kind, section_heading, text, char_count, content_hash, extraction_method, injection_suspected |
| `document_pages` | id, document_id, page_number, method, char_count, ocr_confidence, has_images, headings, table_count, width, height, text |
| `documents` | id, title, filename, category, visibility, patient_id, uploaded_by_id, source_note, content_type, size_bytes, sha256, storage_key, status, extraction_status, error, error_code, page_count, ocr_page_count, chunk_count, table_count, flagged_chunk_count, embedding_model, embedding_dim, pdf_metadata, processing_stage, pages_processed, attempts, processing_started_at, lease_owner, lease_expires_at, created_at, processed_at, indexed_at, deleted_at |
| `fall_detection_settings` | patient_id, enabled, sensitivity, updated_by_id, updated_at |
| `fall_events` | id, patient_id, occurred_at, detected_at, confidence, rule_score, model_probability, model_version, sensitivity, source, explanation, status, reviewed_by_id, reviewed_at, review_note, created_by_id |
| `measurement_imports` | id, patient_id, uploaded_by_id, filename, source, rows_total, rows_imported, rows_duplicate, rows_rejected, errors, created_at |
| `measurements` | id, patient_id, metric_type, value, unit, measured_at, source, device_id, notes, recorded_by_id, import_id, created_at |
| `metric_thresholds` | patient_id, metric_type, low, high, updated_by_id, updated_at |
| `notification_preferences` | user_id, disabled_kinds, live_updates, updated_at |
| `notifications` | id, user_id, patient_id, kind, severity, title, body, link, source_type, source_id, dedupe_key, data, created_at, updated_at, read_at |
| `patient_profiles` | user_id, date_of_birth, sex_at_birth, height_cm, timezone, consent_data_sharing, consent_ai_processing, consent_ai_memory, updated_at |
| `professional_profiles` | user_id, specialty, organization, license_number, verification_status, verified_at, verified_by_id, updated_at |
| `rag_queries` | id, user_id, patient_id, conversation_id, task, question, mode, answer, retrieval, provider, model, input_tokens, output_tokens, latency_ms, created_at |
| `refresh_tokens` | id, user_id, family_id, token_hash, session_started_at, created_at, expires_at, used_at, revoked_at, revoked_reason, ip_address, user_agent |
| `users` | id, email, hashed_password, full_name, role, is_active, failed_login_attempts, locked_until, last_login_at, password_changed_at, email_verified_at, deleted_at, created_at, updated_at |
