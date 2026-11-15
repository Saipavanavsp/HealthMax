# Privacy and data protection (Phase 7)

HealthMax AI processes health data, which most jurisdictions treat as a special category of personal data. The
current deployment is for development and demonstration with **simulated or test data only**. Nothing here is a
compliance certification: **no HIPAA, GDPR or other regulatory compliance is claimed**, and the assessments listed at
the end have not been carried out.

## Data inventory

| Data | Where | Who can see it | Retention / deletion |
| --- | --- | --- | --- |
| Account: e-mail, name, role, password hash (Argon2id), lockout counters | `users` | the user; administrators (account management) | account deletion anonymises the row (kept for audit-log integrity) |
| Patient profile: date of birth, sex at birth, height, time zone, consents | `patient_profiles` | patient; care team (limited) | deleted with the account |
| Professional profile: specialty, organisation, licence number, verification | `professional_profiles` | the professional; administrators | deleted with the account |
| Sessions: refresh-token hashes, IP address, user agent | `refresh_tokens` | the user | expire (7 days, 30 absolute); revoked on logout / password change / deletion |
| Care relationships | `care_relationships` | patient and member | deleted with either account |
| Measurements (11 metrics, source labelled) | `measurements`, `measurement_imports`, `metric_thresholds` | patient; care team with access | deleted with the account; exportable |
| ML outputs: anomaly runs/findings, fall-like events and reviews, activity results | `anomaly_*`, `fall_events`, `activity_predictions` | patient; care team | deleted with the account; exportable |
| Documents: PDF files | object store (SeaweedFS; S3 in production), private bucket | uploader, patient, care team (private); everyone signed in (library) | deletion removes the file, pages, chunks and vectors (metadata tombstone kept); erasure deletes all |
| Extracted page text, chunks, embeddings | `document_pages`, `document_chunks`, `chunk_embeddings` | via the document's visibility | as above |
| Document questions and answers | `rag_queries` | the asker | deleted with the account |
| Agent runs: request text, result, safety verdict | `agent_runs` | requester, patient, professionals with write access, approver | finished runs deleted after 180 days (`AGENT_RETENTION_DAYS`); erasure |
| Agent traces: event and tool records (names, statuses, timings, argument kinds) | `agent_run_events`, `agent_tool_executions` | as the run; administrators (operational, no content) | with the run |
| Workflow checkpoints (in-flight state) | `checkpoint*` (LangGraph) | backend only | deleted when a run finishes; a crashed run's after 24 h (verified: 0 of 34 finished runs had a checkpoint) |
| Approvals, reports, shares | `agent_approvals`, `agent_reports`, `agent_report_shares` | per visibility rules | erasure; shares revocable by the patient |
| AI memory snapshots | `agent_memories` | requester | only with `consent_ai_memory`; deleted on withdrawal and on request |
| Notifications | `notifications` | recipient (re-checked against current access) | read ones deleted after 90 days; erasure |
| Audit log: action, actor, resource, IP, user agent, coded details | `audit_logs` | administrators | kept (integrity); no health values or document text |
| Rate-limit counters, live-event messages | Redis (memory only, no persistence) | backend | seconds to minutes |
| Model artifacts, evaluation results | image / `agent_evaluation_results` | read-only / administrators | synthetic or public research data only; no patient data |

## Data flows

```
Patient/caregiver/professional browser
   │ (1) credentials, readings, CSV, PDFs, questions          ▲ (7) results, notifications, live events (ids only)
   ▼                                                          │
Next.js proxy ──────────────► FastAPI ──(2)──► PostgreSQL (all structured data, extracted text, vectors, audit)
                                 │      ──(3)──► Object store (PDF files; presigned 5-minute download URLs)
                                 │      ──(4)──► Ollama on the same host (prompts: question + retrieved passages or
                                 │                verified fact sentences; only with AI consent)
                                 │      ──(5)──► Redis (rate-limit counters, live-event signals; no health values)
                                 │      ──(6)──► optional, OFF by default, each needs explicit approval:
                                 │                 external LLM (LLM_EXTERNAL_PROCESSING_APPROVED),
                                 │                 PubMed search (AGENT_EXTERNAL_RESEARCH_APPROVED, question text only),
                                 │                 LangSmith (LANGSMITH_TRACING_APPROVED), OTLP collector (operator's own)
                                 ▼
                         stdout logs (no bodies, tokens, prompts, document text or health values; verified)
```

## Controls verified in Phase 7

| Control | Evidence |
| --- | --- |
| Logs carry no passwords, tokens, cookies, e-mail addresses, prompts, document text, health values or query strings | `app/security/log_scan.py` on the live backend and frontend logs after the full Playwright suite: all patterns clean; `test_privacy.py` repeats it in-process at DEBUG level |
| Audit details and agent traces carry no identity fields, health values or content | `test_privacy.py` scans `audit_logs.details`, `agent_run_events.detail`, `agent_tool_executions.arguments/result_summary` |
| Third-party libraries cannot log content | finding P7-12: `pdfminer` logged raw PDF content at DEBUG; now pinned to WARNING with 22 other libraries |
| Private download links | presigned, 300 s; tampered or unsigned URL → 403 (live probe) |
| Consent withdrawal | AI processing consent gates ML methods, LLM use and document uploads; memory consent withdrawal deletes snapshots (Phase 3–5 tests) |
| Account deletion and export | `test_users`, `test_agents_api`, `test_notifications_stream` erasure tests; export includes measurements, ML outputs, documents metadata, questions, workflows and reports |
| Cross-user isolation | [penetration-testing.md](penetration-testing.md) authorization matrix |
| Model/evaluation data separation | evaluation corpora are synthetic or public research datasets; real and synthetic fall evaluations kept apart ([ai-safety.md](ai-safety.md)) |
| Encryption in transit | **localhost HTTP only**; TLS must terminate at a production proxy (HSTS there); database and Redis traffic stay on the Compose network |
| Encryption at rest | **not configured locally** (finding P7-13): Docker volumes, PostgreSQL and SeaweedFS are unencrypted. Production: encrypted volumes/managed storage and `S3_SERVER_SIDE_ENCRYPTION` |

## Regulatory obligations to assess before any real-patient use

These depend on where and by whom the system is deployed; they have **not** been assessed.

| Framework | When it would apply | What it would require (not exhaustive) |
| --- | --- | --- |
| EU GDPR / UK GDPR | processing of personal data of people in the EU/UK | lawful basis and Article 9 condition for health data, explicit consent where relied upon, DPIA, records of processing, processor agreements (hosting, any external LLM), data-subject rights (export and erasure exist; rectification of records is partial), breach notification, data residency/transfer rules |
| US HIPAA | a covered entity or business associate handling PHI | risk analysis, BAAs with every vendor touching PHI, access controls and audit (largely present), encryption, breach notification, minimum-necessary policies |
| Other national privacy laws (e.g. India DPDP Act 2023, Canada PIPEDA/provincial health acts, Australia Privacy Act) | depending on users' location | consent, notice, purpose limitation, cross-border transfer and breach rules |
| Medical device rules (EU MDR, FDA software as a medical device, UK MHRA) | if the software's intended purpose is diagnostic or therapeutic decision support | intended-purpose statement, classification, clinical evaluation, quality management, post-market surveillance; the app currently disclaims diagnosis and treatment but this does not by itself settle classification |

Required before real data: an independent privacy assessment (DPIA or equivalent), legal review of the intended
purpose, vendor agreements, encryption at rest, a least-privilege database role (P7-07), and a documented
retention schedule approved by the data controller.
