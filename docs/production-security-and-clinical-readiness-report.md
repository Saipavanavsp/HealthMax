# HealthMax — Production security and clinical readiness (Phase 14 status)

Date: 2026-11-23. **None of the independent validations has been performed.** This report records their status and
scope so they can be commissioned. It contains no clinical, regulatory or third-party security result, because none
exists.

| Area | Status | Required evidence | What exists today (not a substitute) |
|---|---|---|---|
| 14.1 Independent penetration test | **BLOCKED**: not commissioned | Third-party report covering authentication, authorization, sessions, API, patient isolation, uploads, RAG and prompt injection, agent tools, infrastructure, storage, deployment, secrets, logging; Critical and High fixed and retested | Internal reviews: docs/penetration-testing.md, docs/phase9-3-independent-security-audit.md (developer-run, not independent) |
| 14.2 Clinical safety review | **BLOCKED** | Review by qualified clinicians of fall-like events, activity recognition, anomalies, thresholds, emergency wording, AI summaries, RAG answers, patient and caregiver wording, false positives and negatives; hazard log and safety case | Developer-written safety rules (docs/ai-safety.md); every fall-like event needs human review; no emergency escalation by design |
| 14.3 ML validation | **BLOCKED** | UP-Fall evaluation (complete, lawful download), participant-disjoint and cross-dataset results, error rates, calibration, subgroups where possible, drift monitoring, reproducible provenance | Activity model on UCI-HAR (test macro-F1 0.934) and the WISDM cross-dataset failure (0.102); fall model **synthetic only** (docs/MODEL_CARD.md) |
| 14.4 RAG and agent evaluation | **BLOCKED** | Independent human review of the 30 RAG and 92 agent cases (reviewer and date), plus adversarial cases (injection, cross-patient leakage, tool misuse, unsafe advice, emergency intent, approval bypass) | Developer-labelled **draft** results (docs/agent-evaluation.md, docs/retrieval-evaluation.md) |
| 14.5 Privacy and regulatory | **BLOCKED** | Jurisdiction-specific review: legal basis and consent, retention and deletion, patient rights, processor agreements, residency, auditability, access control, encryption, breach response, third parties; DPIA | Controls documented in docs/privacy.md; **no compliance claimed** |

**Statements that must not be made until these close:**
* the fall model is clinically validated;
* HealthMax is a diagnostic, monitoring-alarm or emergency-response system;
* HealthMax complies with any health-data regulation.
