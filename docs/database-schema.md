# Database schema

PostgreSQL 16 with the pgvector image (the `vector` extension is enabled in Phase 4). Migrations live in
`backend/migrations/versions` and are managed with Alembic.

## Tables (migration `0001`)

### `users`
| Column | Type | Notes |
| --- | --- | --- |
| id | uuid PK | |
| email | varchar(320) unique | Stored lower-cased |
| hashed_password | varchar(255) | Argon2id |
| full_name | varchar(200) | |
| role | varchar(32) + CHECK | `patient`, `caregiver`, `healthcare_professional`, `admin` |
| is_active | bool | |
| failed_login_attempts, locked_until | int, timestamptz | Lockout |
| last_login_at, password_changed_at, deleted_at | timestamptz | `deleted_at` set on erasure (row kept, anonymised, so audit FKs stay valid) |
| created_at, updated_at | timestamptz | |

### `patient_profiles` (1:1 with patient users)
`user_id` PK/FK (cascade), `date_of_birth`, `sex_at_birth`, `height_cm`, `timezone`, and the consent flags
`consent_data_sharing`, `consent_ai_processing` and `consent_ai_memory` (all default false).

### `professional_profiles` (1:1 with professional users)
`user_id` PK/FK, `specialty`, `organization`, `license_number` (self-reported), `verification_status`
(`unverified|pending|verified|rejected`), `verified_at`, `verified_by_id` (FK users, set null).

### `care_relationships`
`id`, `patient_id` FK, `member_id` FK, `relationship_type` (`caregiver|healthcare_professional`),
`status` (`active|revoked`), `created_at`, `revoked_at`. Unique `(patient_id, member_id)`.

### `refresh_tokens`
One row per issued refresh token. A *session* is all rows sharing `family_id`.
`token_hash` (SHA-256, unique; the raw token is never stored), `session_started_at`, `expires_at`,
`used_at` (set on rotation), `revoked_at` and `revoked_reason`, `ip_address`, `user_agent`.

### `audit_logs`
`id`, `created_at` (indexed), `actor_id` (FK users, set null), `action` (indexed, e.g. `auth.login`),
`resource_type`, `resource_id`, `status`, `ip_address`, `user_agent`, `request_id`, `details` (JSONB, never PHI).

## Tables (migration `0002`, health data)

### `measurements`
| Column | Type | Notes |
| --- | --- | --- |
| id | uuid PK | |
| patient_id | uuid FK users (cascade) | |
| metric_type | varchar(32) + CHECK | see [health-data.md](health-data.md) |
| value | float | canonical unit |
| unit | varchar(16) | canonical unit at the time of writing |
| measured_at | timestamptz | truncated to the second |
| source | varchar(32) + CHECK | `device`, `manual`, `simulated`, `model_estimate` |
| device_id, notes | varchar | optional |
| recorded_by_id | uuid FK users (set null) | who wrote it (patient, professional, device gateway) |
| import_id | uuid FK measurement_imports (set null) | set for CSV imports |
| created_at | timestamptz | |

Unique `(patient_id, metric_type, measured_at, source)`, which drives duplicate skipping. Index
`(patient_id, metric_type, measured_at)` serves trend queries.

### `measurement_imports`
One row per CSV upload: `filename`, `source`, `rows_total`, `rows_imported`, `rows_duplicate`, `rows_rejected`,
`errors` (JSONB, first 200 row errors), `uploaded_by_id` and `created_at`.

### `metric_thresholds`
Per-patient overrides of the default highlight thresholds. PK `(patient_id, metric_type)`, with `low`, `high`,
`updated_by_id` and `updated_at`. A missing row means the catalogue defaults apply.

Account erasure deletes all three tables' rows for the patient. Data export includes measurements and custom
thresholds.

## Tables (migration `0003`, ML outputs)

| Table | Purpose | Key columns |
| --- | --- | --- |
| `activity_predictions` | Stored activity-recognition results | `patient_id`, `recorded_at`, `duration_s`, `source` (`device\|simulated\|public_dataset`), `model_version`, `model_variant`, `dominant_activity`, `summary` and `windows` (JSONB) |
| `fall_events` | Fall-like events and their review | `occurred_at`, `confidence`, `rule_score`, `model_probability`, `model_version`, `sensitivity`, `explanation` (JSONB criteria and phases), `status` (`pending_review\|confirmed\|false_alarm`), `reviewed_by_id`, `reviewed_at`, `review_note` |
| `fall_detection_settings` | Per-patient settings | PK `patient_id`, `enabled`, `sensitivity` |
| `anomaly_runs` | One row per analysis | analysis and baseline date ranges, `flagged_days`, `includes_simulated`, `ml_consent`, `report` (JSONB: methods run or skipped, features, thresholds, per-day results) |
| `anomaly_findings` | Flagged days only, for querying | `run_id` (cascade), `day`, `confidence`, `severity`, `methods_flagged`, `deviations` |

Account erasure deletes all of these for the patient, and data export includes them.

## Tables (migration `0004`, documents)

Migration `0004` runs `CREATE EXTENSION IF NOT EXISTS vector`. On managed Postgres, enable pgvector first.

| Table | Key columns |
| --- | --- |
| `documents` | `title`, `filename`, `category`, `visibility` (`private\|library`), `patient_id` (private), `uploaded_by_id`, `source_note`, `size_bytes`, `sha256` (duplicate detection), `storage_key`, `status` (`processing\|ready\|failed`), `error`, `page_count`, `chunk_count`, `table_count`, `embedding_model` |
| `document_chunks` | `document_id` (cascade), `chunk_index`, `page`, `kind` (`text\|table`), `text`, `embedding vector(384)`. HNSW index `vector_cosine_ops`. |
| `rag_queries` | `user_id`, `patient_id`, `question`, `mode`, `answer` (JSONB), `provider`, `model`, `input_tokens`, `output_tokens`, `latency_ms` |

The models use a type that maps to `vector(384)` on PostgreSQL and JSON on SQLite. Account erasure deletes
the patient's documents (including stored files), chunks and questions.

## Tables (migrations `0005` and `0007`, agent workflows)

| Table | Key columns |
| --- | --- |
| `agent_runs` | `requested_by_id`, `patient_id`, `conversation_id`, `task`, `request`, `intent`, `report_type`, `period_start/end`, `options`, `status` (`queued\|running\|awaiting_approval\|completed\|rejected\|blocked\|expired\|failed\|cancelled`), `route`, `authorization_status`, `consent_status`, `result`, `safety`, `safety_outcome`, `human_approval_status`, `retry_count`, `idempotency_key` (unique per requester, partial index), `request_hash`, tokens, timings, `error_code` |
| `agent_run_events` (was `agent_steps`) | `run_id`, `seq` (unique per run), `agent`, `kind`, `name`, `status`, `attempt`, `started_at`, `finished_at`, `duration_ms`, `error_type`, tokens, `detail` (scrubbed) |
| `agent_tool_executions` | `run_id`, `seq`, `agent`, `tool`, `status` (`ok\|error\|timeout\|denied\|circuit_open`), `attempt`, timings, `error_type`, tokens, `arguments` (names and kinds), `result_summary` |
| `agent_approvals` | `run_id` (unique), `action`, `approver_user_id`, `patient_id`, `recipient_user_id`, `report_id`, `data_hash`, `status` (`pending\|approved\|rejected\|expired`), `requested_at`, `expires_at`, `decided_by_id`, `decided_at`, `note` |
| `agent_reports` | `run_id`, `patient_id`, `created_by_id`, `report_type`, period, `status` (`draft\|recorded\|blocked`), `title`, `content`, `content_hash`, `recorded_at` |
| `agent_report_shares` | `report_id`, `patient_id`, `recipient_id` (unique per report), `shared_by_id`, `approval_id`, `revoked_at` |
| `agent_memories` | consented snapshots per requester and patient |
| `agent_evaluation_results` | `evaluation_id`, `suite`, `case_id`, `passed`, `expected`, `observed`, `metrics`, `labels_status` |
| `checkpoint*` | LangGraph `PostgresSaver` tables, created by the saver; excluded from `alembic check` |

Migration `0007` renames `agent_steps` to `agent_run_events`, moves tool rows to `agent_tool_executions`, backfills
`request` from `question`, and closes v1 approvals that were still pending (they were not bound to an approver) as
`expired`. Its downgrade restores the v1 tables. Round trip verified on a copy of the development data.

## Tables (migration `0008`, notifications)

| Table | Key columns |
| --- | --- |
| `notifications` | `user_id` (recipient), `patient_id`, `kind`, `severity` (`info\|attention\|urgent`), `title`, `body`, `link` (in-app path), `source_type/id`, `dedupe_key` (unique per user), `data` (counts and codes), `created_at`, `updated_at`, `read_at` |
| `notification_preferences` | PK `user_id`, `disabled_kinds`, `live_updates` |

Account erasure deletes notifications to and about the user and their preferences. Read notifications older than
90 days are deleted at startup.

## Migrations `0009`-`0011` (accounts and replicas)

| Migration | Change |
| --- | --- |
| `0009` | `users.email_verified_at`; table `account_tokens` (`user_id`, `purpose`, `token_hash` unique, `email_hash`, `created_at`, `expires_at`, `used_at`); existing accounts marked verified |
| `0010` | `lease_owner`, `lease_expires_at` on `agent_runs` and `documents` (work leases) |
| `0011` | `account_tokens.purpose` gains `change_email` (CHECK constraint replaced); nullable `account_tokens.new_email` (pending address, cleared once used or superseded) |

All three only add nullable columns, a table or an allowed value, so the previous release runs on the new schema.
Account erasure deletes the user's `account_tokens`. Head: `0011`.

## Migration workflow

```bash
# after changing models (run where psycopg can reach Postgres; on Windows hosts use the container):
docker compose run --rm --no-deps -v "$PWD/backend:/app" -u root --entrypoint alembic backend \
  revision --autogenerate -m "describe change"
# review the generated file, then:
alembic upgrade head
alembic check            # fails if models and migrations disagree
```

CI runs `upgrade head`, then `check`, then `downgrade base`, then `upgrade head` against PostgreSQL on every
pull request.
