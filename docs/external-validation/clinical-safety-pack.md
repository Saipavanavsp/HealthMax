# Clinical safety review pack (14.2)

## 1. Intended use (as built)

HealthMax helps patients keep a record of their own measurements and lets them share it with a caregiver or a
healthcare professional they choose. It shows trends against user-set thresholds, answers questions from uploaded
documents with page citations, flags readings and movement patterns that may deserve attention, and drafts reports
that a human must approve before they are recorded or shared.

**It is not intended to diagnose, treat, triage, monitor in real time or raise emergency alarms.** It does not
replace clinical judgement or emergency services.

## 2. Restrictions in force

* Synthetic data only; not for real patients.
* Every AI output is labelled informational; the safety agent rejects diagnoses, dosing and treatment changes,
  certainty claims and fall claims before anything is released ([../ai-safety.md](../ai-safety.md)).
* Fall-like events and anomalies are **candidates for human review**, never alerts to emergency services.
* "Urgent" wording points the user to a clinician or emergency services; the system itself does not escalate.

## 3. Functions with clinical relevance

| Function | What it outputs | Main hazards |
|---|---|---|
| Thresholds and trends | Out-of-range flags against user-set limits | Wrong limits; missed or false flags; stale data shown as current |
| Activity recognition | Activity class per window (UCI-HAR CNN) | Misclassification out of distribution (cross-dataset macro-F1 collapses to 0.10) |
| Fall-like event detection | Candidate events for review | **Trained and evaluated on synthetic signals only**; real sensitivity/specificity unknown; false reassurance |
| Anomaly detection | Days with unusual changes | Spurious or missed changes; confounding |
| Document Q&A (RAG) | Answers with page citations, or "insufficient evidence" | Hallucination, mis-citation, outdated documents, injected instructions |
| Agent reports | Draft reports, approval-gated | Unsafe wording, omission, wrong patient, over-reliance |
| Care-team sharing | Access for caregivers/professionals | Delayed revocation; wrong recipient |

## 4. False positives and false negatives

* No figure in the repository describes real-world clinical accuracy. Developer figures: [../MODEL_CARD.md](../MODEL_CARD.md),
  [../retrieval-evaluation.md](../retrieval-evaluation.md), [../agent-evaluation.md](../agent-evaluation.md).
* A missed fall-like event or anomaly (false negative) is the highest-severity hazard: the product must never be
  presented as a safety net.
* False positives create alarm and alert fatigue; the human-review step is the control.

## 5. Human review requirements (implemented)

* Every fall-like event has a review state; nothing is confirmed automatically.
* Agent actions that record or share a report need the bound approver's decision; approvals expire and are never
  auto-approved (also after crash recovery - tested).
* Professionals must be verified by an administrator before writing to a record (enforced in staging/production).

## 6. Emergency-event limitations

* No real-time processing guarantee; data may be delayed or missing; the stream is best-effort.
* No integration with emergency services, wearables' alarm channels or clinical systems.
* The UI and every AI answer repeat that urgent concerns go to a clinician or emergency services.

## 7. Questions for the clinical reviewers

1. Is the intended-use statement accurate and sufficiently restrictive for the target users?
2. Are the safety agent's rules (no diagnosis, dosing, treatment change, certainty, fall claims) complete? Which
   phrasings slip through? (`backend/app/agents/safety.py`, safety cases in `backend/app/ml/agent_eval/cases.json`)
3. Are threshold defaults and metric units clinically sensible? Should any metric be removed?
4. Is "fall-like event" language adequate, given the synthetic-only model? Should the feature be disabled for any
   real-world pilot until 14.3 is complete?
5. Are the approval and sharing flows appropriate for caregivers and professionals?
6. Hazard log: which hazards above (and others) need risk controls before a pilot, and what residual risk is
   acceptable?
7. Which outputs would need clinical sign-off text, and by whom?

Deliverables expected: hazard log, safety case or equivalent, list of required changes, conditions for any pilot.
