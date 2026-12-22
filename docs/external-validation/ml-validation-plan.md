# ML validation pack and external validation plan (14.3)

## 1. What exists (developer results; not independent)

| Model | Data | Evaluation | Result | Meaning |
|---|---|---|---|---|
| Activity recognition, 1-D CNN (served, ONNX) | UCI-HAR (public), **participant-disjoint** split; 9 test participants | Test accuracy / macro-F1 | **0.934 / 0.934**; random-forest baseline 0.922 | Performance on UCI-HAR's own protocol (waist-worn phone, lab activities) |
| Activity, accelerometer-only cross-dataset check | Train UCI-HAR, test WISDM | Macro-F1 | 0.874 on UCI test participants -> **0.102 on WISDM** | **Does not generalise** to another device placement/population. No real-world claim is possible |
| Fall-like event detector | **Synthetic signals only**: 60 generated participants, subject-disjoint 35/10/15, 690 test windows | Sensitivity, specificity, F1 | Near-perfect on synthetic windows | **Says nothing about real falls.** The synthetic task is too easy; real-world performance is unknown |
| Fall detector on real data | UP-Fall (public, licence-restricted) | - | **Not done**: download incomplete (519 of 561 files) | Open |
| Anomaly detection | Simulated measurements | Synthetic scenarios | See [../MODEL_CARD.md](../MODEL_CARD.md) | Not validated on real longitudinal data |

The app labels the fall model synthetic everywhere (`data_kind: "synthetic"`, `real_world_validation: "not
performed"`); synthetic and real evaluations are never combined. Artifacts are versioned and checksummed
(`ml/models/artifacts`, verified at load; CI ML job).

## 2. What must not be claimed

* Synthetic fall results are not accuracy, sensitivity or specificity for real falls.
* UCI-HAR accuracy is not real-world activity-recognition accuracy.
* Developer-run results are not independent validation.

## 3. External validation plan (for the ML reviewer to adapt)

| Step | Activity recognition | Fall-like events | Anomalies |
|---|---|---|---|
| Data | UCI-HAR + at least one independent dataset matching the target sensor placement | **UP-Fall complete download** (licence), plus a second dataset if available | Real or realistic longitudinal measurements, de-identified, lawful basis |
| Split | Participant-disjoint; no subject in two splits | Participant-disjoint; leave-subjects-out | Patient-disjoint, time-ordered |
| Metrics | Accuracy, macro-F1, per-class recall, confusion matrix | Sensitivity, specificity, PPV, false alarms per day of normal activity, time to detection | Precision/recall against clinician-labelled events |
| Calibration | Reliability diagrams, ECE | Same; threshold selection documented | Same |
| Subgroups | Age, sex, gait aids, device placement (report where data allow; say where it does not) | Same | Same |
| Robustness | Cross-dataset, sensor noise, sampling-rate changes | Near-falls, sitting down hard, dropped phone, jumps | Missing data, device changes |
| Drift | Plan for monitoring input distributions after deployment | Same | Same |
| Reporting | Model card update with confidence intervals; dataset versions recorded (P7-16) | Same | Same |

Code paths: `ml/healthmax_ml/` (training and evaluation pipelines), `docs/ml.md` (commands), `backend/app/ml/`
(evaluation scripts used by the app).

Acceptance criteria are for the clinical and ML reviewers to set jointly (e.g. minimum sensitivity with a bounded
false-alarm rate) before any real-world use.
