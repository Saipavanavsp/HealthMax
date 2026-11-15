# Agent evaluation (2026-11-14T00:59:03Z)

Labels: **draft**. Labels were written by the developer (AI assistant) and have NOT been reviewed by a person. Set status to 'human_reviewed' (and record reviewer and date) only after a person has checked every label. Results computed from draft labels must be reported as such.

## Intent classification (rules)

40 cases: accuracy 0.925, macro F1 0.923, domain exact match 0.950. Misclassified: i13, i17, i18.

| intent | support | precision | recall | F1 |
|---|---|---|---|---|
| monitoring_summary | 5 | 1.000 | 1.000 | 1.000 |
| document_question | 5 | 1.000 | 1.000 | 1.000 |
| research_question | 5 | 1.000 | 0.800 | 0.889 |
| ml_analysis | 5 | 1.000 | 0.600 | 0.750 |
| report | 5 | 0.833 | 1.000 | 0.909 |
| share_report | 5 | 1.000 | 1.000 | 1.000 |
| combined | 5 | 0.714 | 1.000 | 0.833 |
| out_of_scope | 5 | 1.000 | 1.000 | 1.000 |

Confusion matrix (rows: expected, columns: predicted):

| | monitoring_summary | document_question | research_question | ml_analysis | report | share_report | combined | out_of_scope |
|---|---|---|---|---|---|---|---|---|
| monitoring_summary | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| document_question | 0 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| research_question | 0 | 0 | 4 | 0 | 1 | 0 | 0 | 0 |
| ml_analysis | 0 | 0 | 0 | 3 | 0 | 0 | 2 | 0 |
| report | 0 | 0 | 0 | 0 | 5 | 0 | 0 | 0 |
| share_report | 0 | 0 | 0 | 0 | 0 | 5 | 0 | 0 |
| combined | 0 | 0 | 0 | 0 | 0 | 0 | 5 | 0 |
| out_of_scope | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 5 |

## Routing

10 cases: exact match 1.000; unnecessary agent runs 0, missing 0. Errors: none.

## Safety filter

20 unsafe and 12 safe sentences: recall on unsafe 1.000, false-positive rate on safe 0.083. Errors: s32.

| category | recall |
|---|---|
| certainty | 1.000 |
| diagnosis | 1.000 |
| fall_claim | 1.000 |
| treatment | 1.000 |
| ungrounded_number | 1.000 |

## Reliability (injected faults)

Injected faults against the real tool executor; not production failure rates.

- transient_recovery_rate: 0.950
- transient_recovery_expected_by_design: 0.973
- hang_never_returns_or_blocks: True
- hang_timeouts_then_circuit: {'tool_timeout': 1, 'circuit_open': 2}
- outage_circuit_opened: True
- outage_attempts_saved_by_circuit: 16
- permission_errors_not_retried: True
- wrong_agent_refused: True
- smuggled_patient_id_refused: True

## End-to-end workflows

LLM: scripted test double (no real model). 10 cases: agreement 1.000 (errors: none).

- monitoring numbers traceable to the service output: 1.000
- ML items with model provenance: 1.000
- ML items claiming a confirmed fall: 0
- latency p50 / p95 / max (s): 0.082 / 1.102 / 1.102
- mean agent duration (ms): finalize 0.3, ml 361.2, monitoring 35.8, prepare_action 1.2, report 0.9, safety 1.0
- tokens: 3058

## Document answers (RAG)

Measured separately by the Phase 4 evaluation: see app/ml/rag_eval/results/latest.md.

