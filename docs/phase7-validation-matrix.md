# Phase 7 validation matrix

Status of every phase on 2026-11-15. Three separate questions per phase:

- **Implemented**: the feature exists and works end to end in the local stack.
- **Internally validated**: automated tests, live checks or evaluations by the development team, with saved
  evidence (paths under `security-reports/stage11/` unless stated).
- **Independently validated**: checked by someone outside the development team (penetration tester, clinician,
  human reviewer of evaluation labels, regulator). **No phase has any independent validation yet.**

| Phase | Implemented | Internally validated (evidence) | Independent validation | Open items |
| --- | --- | --- | --- | --- |
| 1. Foundation and authentication | Yes | Yes: auth, sessions, refresh rotation and reuse detection, Argon2id, lockout, rate limits, RBAC, export and erasure, audit (`test_auth.py`, `test_security.py`, `test_rbac.py`, `test_users.py`, `test_security_authz.py`; live probe `results/stage10-probe.json`) | None | Password reset and e-mail verification (P7-10); least-privilege DB role (P7-07); independent penetration test |
| 2. Healthcare data and monitoring | Yes | Yes: 11 metrics, units, plausibility, CSV, duplicates, device batches, simulated-data labelling, trends, thresholds, notifications (`test_health_api.py`, `test_monitoring_unit.py`, `test_notifications_stream.py`; e2e `monitoring`, `phase6`) | None | Threshold alerts are highlights, not clinical alarms; no clinical review of thresholds |
| 3. Machine learning | Yes | Partly: artifacts verified, inference of every served model, CPU/CUDA equivalence, consent, missing-model behaviour (`ml-junit.xml`, `ml-regression-check-*.log`, `test_ml_api.py`, `test_ml_validation.py`). Evaluations: HAR on UCI HAR (real, lab data); **fall model on synthetic data only**; anomaly detection on simulated data only | None | **UP-Fall real-world fall validation outstanding**; WISDM transfer collapse (macro-F1 0.102); dataset version missing (P7-16); anomaly false-alarm range (P7-15) |
| 4. Document intelligence and RAG | Yes | Partly: extraction, OCR, chunking, embeddings (fastembed, Ollama live; hash in tests), isolation, hybrid search, re-ranking (live, `results/stage10-rerank.json`), citations, injection defences (`test_document_intelligence.py`, `test_documents_api.py`, `test_rag_unit.py`; e2e `documents`; red-team). Evaluation on a 6-document fictional corpus (`rag_eval/results/latest.md`) | None. **30 reference cases are draft** (not human-reviewed) | Human review of the 30 cases; sentence-transformers provider not exercised; lexical verification limits |
| 5. Multi-agent orchestration | Yes | Partly: six agents, routing, tool permissions, checkpoints, recovery, retries, timeouts, circuit breaker, bound approvals, expiry, fingerprints, idempotency, fail-closed safety (`test_agents_api.py`, `test_agent_safety.py`, `test_agent_bypass.py`, `test_recovery.py`; e2e `agents`; recovery drill). Evaluation `agent_eval/results/ollama-qwen3-8b/latest.md` | None. **92 evaluation cases are draft** | Human review of the 92 cases; rule-based intent (0.925 on draft labels) and lexical safety rules |
| 6. Complete application | Yes | Yes: dashboard, assistant, progress, history, document selection, caregiver and professional care centre, notifications and preferences, live updates, polling fallback, printing, phone layout, access revocation (8 Playwright flows, `playwright-junit.xml`; 54 unit tests) | None (no usability or accessibility audit) | Urgent-event escalation not implemented (in-app only); Chromium only |
| 7. Security and reliability | Yes (Stages 1–11) | Yes: internal review, authorization matrix, privacy and log scans, AI red-team, load (5–50 users), recovery drill (9 scenarios), dependency/container/secret scans, full regression ([phase7-final-security-report.md](phase7-final-security-report.md)) | **None: independent penetration test outstanding** | Open findings P7-07, P7-10, P7-13, P7-16; exceptions E1–E9; multi-replica recovery; backup/restore; CI never run |

## Evaluation datasets

| Dataset | Size | Label status | Where |
| --- | --- | --- | --- |
| RAG reference questions (Phase 4) | 30 questions over 6 fictional PDFs | **draft**, `reviewed_by: null` | `backend/app/ml/rag_eval/questions.json` |
| Agent evaluation cases (Phase 5) | 92 (40 intent, 10 routing, 32 safety, 10 end-to-end) | **draft** | `backend/app/ml/agent_eval/cases.json` |
| Fall model test set | 690 synthetic windows | synthetic, generated | fall model `metadata.json` |
| UP-Fall (real) | 519 of 561 trials downloaded | not used for training or evaluation | `ml/datasets/raw/upfall/` (git-ignored) |

Labels are changed to `human_reviewed` only after a person has checked every label; that has not happened.
