# Model card: HealthMax AI models (Phase 3)

Every number below was produced by the pipeline in `ml/` (or `backend/app/ml/evaluate_anomaly.py`) and is
stored in the artifact metadata (`ml/models/artifacts/<model>/<version>/metadata.json`) and in MLflow. The
web app's **Model performance** and **Model evaluation** pages read the same metadata. None of these models
is a medical device and none has been clinically validated. Outputs are informational, never diagnoses.

---

## 1. Human activity recognition (`har`, version `20261113T1231Z`)

**Intended use.** Research and demonstration: estimate what a person was doing (walking, upstairs,
downstairs, sitting, standing, lying down) from a waist-worn phone, for activity summaries a person or their
care team can look at. **Not for** clinical decisions, mobility assessment, or any safety function.

**Input.** 2.56-second windows (128 samples at 50 Hz, 50% overlap). Acceleration in g including gravity and
gyroscope in rad/s. Other rates are resampled; m/s² is converted.

**Training and evaluation data.** UCI HAR (Anguita et al., 2013; CC BY 4.0): 30 adults aged 19 to 48, Samsung
Galaxy S II on the waist, scripted lab activities. Dataset version `sha256:2bda93d412058830`.

| Set | Participants | Windows | Use |
| --- | --- | --- | --- |
| Training | 17 (1, 3, 5, 6, 7, 8, 11, 14, 15, 16, 19, 21, 22, 23, 27, 28, 29) | 5,800 | Fitting; feature-model choice by 5-fold GroupKFold |
| Validation | 4 (17, 25, 26, 30) | 1,552 | Early stopping and choosing the served model |
| Test | 9 (official UCI test split: 2, 4, 9, 10, 12, 13, 18, 20, 24) | 2,947 | Reported only |

The split is subject-disjoint and asserted in code (`LeakageError` otherwise).

**Results on the 9 test participants.**

| Model | Validation macro-F1 | Test accuracy | Test macro-F1 | Training time |
| --- | --- | --- | --- | --- |
| Random forest, 200 trees, 171 features (baseline) | 0.919 | 0.924 | 0.922 | 0.6 s (CPU) |
| Feature model: logistic regression, 171 features (best by grouped CV: 0.907 vs. HGB 0.903 / 0.902) | 0.949 | 0.934 | 0.934 | 0.7 s (CPU) |
| **1-D CNN, 4 conv blocks, 115k parameters (served)** | **0.964** | **0.934** | **0.934** | 35.7 s (RTX 5050, bf16) |
| CNN-LSTM, 2 conv blocks + BiLSTM, 90k parameters | 0.957 | 0.920 | 0.919 | 20.1 s (RTX 5050, bf16) |

Per-class test F1:

| | Walking | Upstairs | Downstairs | Sitting | Standing | Lying |
| --- | --- | --- | --- | --- | --- | --- |
| Random forest | 0.945 | 0.953 | 0.900 | 0.861 | 0.874 | 1.000 |
| Feature model | 0.952 | 0.933 | 0.936 | 0.886 | 0.895 | 1.000 |
| CNN (served) | 0.971 | 0.958 | 0.949 | 0.853 | 0.880 | 0.995 |
| CNN-LSTM | 0.977 | 0.954 | 0.958 | 0.786 | 0.846 | 0.995 |

Both learned models beat the random-forest baseline by about 1 point of macro-F1; the CNN and the feature
model are tied on test. The CNN-LSTM is not served by default but can be selected (`model=cnn_lstm`); it
peaked early (best validation epoch 5 of 40) and generalised worse. The ONNX exports match PyTorch to within
2.1 × 10⁻⁶ (CNN) and 2.4 × 10⁻⁶ (CNN-LSTM). Serving runs on the CPU with ONNX Runtime.

**Cross-dataset check.** An accelerometer-only model reaches macro-F1 0.874 on the UCI test participants but
**0.102** on WISDM v1.1 (phone in a trouser pocket, gravity on a different axis). Trained and tested within
WISDM it reaches 0.819, so the data is learnable; the model is simply **not robust to wear position**.

**Known failure modes.** Sitting read as standing (41 of 491 sitting windows for the CNN, 109 for the
CNN-LSTM): a waist phone sees similar orientation for both. Activities outside the six classes (running,
cycling, falls, transitions) are forced into one of them. Other wear positions or orientations collapse
accuracy.

**Bias considerations.** 30 adults aged 19 to 48, likely without mobility impairments; no data on older
adults, children, people using walking aids or wheelchairs, or different gaits. Accuracy for those groups is
unknown and probably lower, which matters most for exactly the people a health app may serve. Demographics
beyond age are not reported in the dataset, so subgroup performance cannot be measured.

---

## 2. Fall-like event detection (`fall`, version `20261113T1301Z`)

> **Outstanding limitation: real-world validation has not been done.** This version is trained and evaluated on
> synthetic signals only. No accuracy figure on this page or anywhere in the app describes real falls. The model
> is labelled synthetic in the model pages and in every agent output (`data_kind: "synthetic"`,
> `real_world_validation: "not performed"`), synthetic and real-data evaluations are never combined, and every
> fall-like event requires human review. Closing this gap needs the UP-Fall data (see docs/ml.md) and, beyond
> that, validation with the intended users outside a lab.

**Intended use.** Flag movement patterns that *resemble* a fall so that a person reviews them. Every event
starts as `pending_review` and needs a human to confirm it or mark it a false alarm. The system never
contacts anyone automatically. **Not** a medical alarm or a safety system.

**How it works.** Acceleration peaks of 1.8 g or more become candidates. Each gets a 6-second window, which is
scored by (a) transparent threshold rules (impact ≥ 2.5 g plus two of free fall, stillness and posture
change; our own defaults, not validated thresholds), always available and the only method without AI
consent, and (b) the served classifier, with consent. The decision threshold is fixed at 0.5.

**Models compared.** Threshold rules (baseline), gradient boosting on 10 phase features (traditional ML) and
a lightweight 1-D CNN on the raw window (deep learning). The served classifier is chosen on validation F1.

**Training data in the installed version: SYNTHETIC.** The real-data pipeline for the **UP-Fall Detection
Dataset** (Martinez-Villaseñor et al., 2019: 17 adults, 5 fall types, 6 daily activities, waist IMU) is
implemented and tested, and its loader was checked on 108 real trials. The full download was blocked by
Google Drive's per-IP throttling while this version was trained (see docs/ml.md for how to supply the file).
Until it is retrained on UP-Fall, the installed version is trained and evaluated on generated signals: 60
synthetic participants, subject-disjoint split 35 / 10 / 15, 690 test windows.

| Model (synthetic test windows) | Validation F1 | Sensitivity | Specificity | Precision | F1 |
| --- | --- | --- | --- | --- | --- |
| Threshold rules (baseline) | 0.850 | 0.985 | 0.762 | 0.727 | 0.837 |
| **Gradient boosting (served)** | **0.997** | 0.996 | 1.000 | 1.000 | 0.998 |
| 1-D CNN | 0.888 | 0.874 | 0.879 | 0.822 | 0.847 |

Rules false-alarm rate by activity: phone drop 100%, jump 67%, everything else 0%. **The near-perfect
classifier score shows the synthetic task is too easy. It says nothing about real falls; real-world
performance is unknown.** When trained on UP-Fall, the pipeline also reports events detected and false
alarms per hour on the test participants' continuous recordings.

**Known failure modes.** Falls without a hard impact (slow collapse, sliding from a chair) produce no
candidate. Jumps and dropped phones trigger the rules. On real UP-Fall waist data, fall impacts peak at only
about 2.1 to 4 g while jumping reaches about 4 g, so impact strength alone does not separate them.

**Bias considerations.** UP-Fall participants are 17 young, healthy adults falling onto mattresses in a lab.
Older adults fall differently (slower, more often sideways or while transferring) and are the main intended
beneficiaries, so performance for them is unknown. Only a waist-worn sensor is supported.

---

## 3. Unusual-change (anomaly) detection (`anomaly`, version `20261113T1239Z`)

**Intended use.** Compare a person's recent days with **their own** baseline and explain which measurements
moved, as a prompt to look more closely. Not a diagnosis, and a normal result rules nothing out.

**Methods.** Fitted per patient at analysis time, never trained across patients.
- **Robust z-score** (always on): rolling median and MAD over the trailing 42 days, computed only from days
  before the one being scored (no look-ahead), flagged at |z| ≥ 3.5 (Iglewicz & Hoaglin's modified z cut-off).
- **Isolation Forest** and an **MLP autoencoder** (with AI consent only): fitted on the earlier 75% of the
  baseline; each threshold is the highest score on the later 25% of baseline days.
- **Decision:** unusual if the robust z-score flags the day or two methods agree.

**Evaluation: SIMULATED, planted episodes.** 30 simulated patients (evaluation seeds 1001 to 1030), each with
60 days created by the production simulator, which documents a 3-day episode of raised heart rate,
temperature and respiratory rate. The production analysis service checks the last 14 complete days
(420 days, 90 episode days). Thresholds were fixed beforehand and not tuned on these results.

| Decision | Episode days found | Day precision | False alarms per normal day | Per 30 normal days |
| --- | --- | --- | --- | --- |
| Robust z-score (also the no-consent mode) | 90/90 (100%) | 0.89 | 3.3% | 1.0 |
| Isolation Forest alone | 71/90 (79%) | 0.70 | 9.4% | 2.8 |
| Autoencoder alone | 90/90 (100%) | 0.66 | 13.9% | 4.2 |
| **Combined decision (used in the app)** | **90/90 (100%)** | **0.81** | **6.4%** | **1.9** |

On episode days, 77% of the named deviations were measurements that were actually changed (heart rate 27%,
overnight heart rate 27%, temperature 19%, respiratory rate 5%). On this simulator the ML methods add false
alarms without finding more, because the planted episode is a set of simple per-feature shifts. They are
meant for unusual *combinations*, which this simulator does not test.

**Known failure modes and bias.** Needs at least 14 baseline days (21 for the autoencoder). Slow drifts get
absorbed into the rolling baseline. Expect about one to two false alarms a month of normal data. The
simulator's notion of "normal" variation is our own; real patients with irregular routines, shift work or
chronic conditions will see more flags.

---

## Data handling

- Inference runs inside the HealthMax API. Patient data is not sent to any external service.
- MLflow and ONNX Runtime telemetry are disabled.
- Artifacts are SHA-256 verified before loading (joblib files are pickles); a tampered file is refused and
  `/readyz` reports it.
- Learned models run only with the patient's AI-analysis consent. Without it, only the rules and the
  statistical method run.
- Public datasets are used locally under their terms and are never redistributed; demo recordings in the
  app are UCI HAR test windows (CC BY 4.0) or synthetic.
