# Machine learning: setup, training and evaluation

Results, intended use and limitations are in [MODEL_CARD.md](MODEL_CARD.md). This page covers how to
reproduce them and how the models are served.

## Layout

```
ml/
  healthmax_ml/            shared package, used for training AND imported by the API for inference
    datasets/              download.py (UCI HAR, WISDM, UP-Fall), uci_har.py, wisdm.py, upfall.py,
                           mobiact.py, synthetic_falls.py
    preprocessing/         units, resampling, sliding windows, Butterworth low-pass (SciPy)
    feature_engineering/   har_features.py (171 window features), fall_features.py (10 phase features)
    training/              train_har.py, train_fall.py, splits.py (subject splits + leakage checks),
                           nn.py (PyTorch loop, ONNX export), cnn.py (CNN, CNN-LSTM, fall CNN), tracking.py
    evaluation/            metrics.py (classification / binary metrics, confusion plots)
    models/                registry.py (versioned artifacts with SHA-256 verification)
    inference/             har.py, fall.py, fall_rules.py, anomaly.py
  models/artifacts/        trained, versioned artifacts (committed; har, fall, anomaly)
  datasets/raw/            downloaded datasets (git-ignored, never baked into images)
  mlruns/                  MLflow tracking store (git-ignored)
  tests/                   ML unit tests (no datasets needed)
```

Because one package is used for both training and serving, the API computes exactly the features the
models were trained on.

## Environment

Training runs in the `ml` container (Python 3.11, PyTorch 2.11 with CUDA 12.8, scikit-learn 1.7.2, MLflow).
The CUDA 12.8 build supports Blackwell GPUs such as the RTX 50 series (sm_120).

```bash
docker compose --profile ml build ml
# GPU check: run before training
docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile ml run --rm ml python -m healthmax_ml.check_env
```

Expected on the reference laptop: `cuda_available: True`, `gpu: NVIDIA GeForce RTX 5050 Laptop GPU`,
`compute_capability: 12.0`, `cuda_kernel_check: True`. Without a GPU, everything runs on the CPU (add
`--cpu` to force it); the neural networks then take a few minutes instead of under a minute.

> **Hybrid-CPU performance trap.** On Intel P/E-core laptops inside Docker, scikit-learn's OpenMP code can
> slow down by orders of magnitude when it uses every logical CPU. We measured 582 s for one
> HistGradientBoosting fit at the default thread count against about 2 s with 8 threads. The images set
> `OMP_NUM_THREADS` (8 for ML, 4 for the API, 2 in CI).

## Datasets

```bash
docker compose --profile ml run --rm ml python -m healthmax_ml.datasets.download uci_har wisdm upfall
```

| Dataset | Used for | Source and terms |
| --- | --- | --- |
| UCI HAR | Activity recognition (train / validate / test) | Official UCI archive (Hugging Face mirror `udayl/UCI_HAR` as fallback); CC BY 4.0. Structurally verified (window counts, 128 samples, 30 subjects). |
| WISDM v1.1 | Cross-dataset check only | Fordham University WISDM lab. |
| UP-Fall Detection | Fall detection (train / validate / test) | Martinez-Villaseñor et al., *Sensors* 2019, doi:10.3390/s19091988. Publicly downloadable from the authors' Google Drive folder; citation required; **no explicit data licence**, so it is used locally and never redistributed. Only the sensor CSVs (561 trials) are fetched, not the camera images. |
| MobiAct v2 | Optional alternative fall dataset | Must be requested from the BMI lab (<https://bmi.hmu.gr/>). Extract *Annotated Data* to `ml/datasets/raw/mobiact/`. |

The UP-Fall downloader first tries the authors' single consolidated sensor file ("Complete Downloads" >
"Data Set" on <https://sites.google.com/up.edu.mx/har-up/>). Google Drive throttles automated downloads per IP
address, so if that is refused, download the file in a browser, save it as
`ml/datasets/raw/upfall/CompleteDataSet.csv` and rerun the same command: it verifies the header, counts the
trials present and writes the manifest. Otherwise it falls back to the 561 per-trial files. It caches the folder listing, retries each file with back-off and records any file that
Google Drive refuses in `manifest.json` (`missing`, `verification`) instead of failing the whole run.
Rerunning it resumes. The trials that were actually present are what the dataset version hash covers.

Fall training uses, in order of preference: UP-Fall, then MobiAct, then synthetic signals (labelled
`"synthetic": true` everywhere). Demo recordings shipped with the app are always **synthetic**, because the
public datasets are not redistributed.

Respect each dataset's licence and terms.

## Training

```bash
GPU="-f docker-compose.yml -f docker-compose.gpu.yml"
docker compose $GPU --profile ml run --rm ml python -m healthmax_ml.training.train_har --epochs 40
docker compose $GPU --profile ml run --rm ml python -m healthmax_ml.training.train_fall --epochs 40
```

**Activity recognition** trains four models on the same subject split: a random-forest baseline, a feature
model (logistic regression or HistGradientBoosting, chosen by 5-fold GroupKFold over training participants),
a 1-D CNN and a CNN-LSTM. The served model is the one with the best validation macro-F1; test results are
reported and never used to choose.

**Fall detection** compares the transparent threshold rules (baseline), gradient boosting on phase features
(traditional ML) and a small 1-D CNN on the raw 6-second window (deep learning). The decision threshold is
fixed at 0.5 and the served classifier is the one with the higher validation F1. Besides window metrics, the
test participants' full recordings are scanned with the same code the API uses, giving events detected and
**false alarms per hour of daily activity**.

**Splits.** All splits are by participant (`training/splits.py`). `assert_disjoint` raises `LeakageError`
if any participant appears in two sets, and the training scripts call it before fitting.

Each run writes a new version folder under `ml/models/artifacts/<model>/` and points `CURRENT` at it. The
folder holds the model files, demo recordings, confusion matrices and `metadata.json`, which contains the
metrics, dataset version, split participants, environment, training durations, MLflow run id, limitations
and file checksums. The API image copies `ml/models/artifacts/`, so **rebuild the backend image after
retraining**.

**Anomaly detection** has no training step: models are fitted per patient at analysis time. Its planted-
episode evaluation runs the production simulator and analysis service end to end:

```bash
docker compose --profile test run --rm --no-deps backend-test python -m app.ml.evaluate_anomaly --seeds 30
```

This writes `ml/models/artifacts/anomaly/<version>/` (`evaluation.json`, `report.md`, `metadata.json`).

## Experiment tracking

```bash
docker compose --profile ml run --rm --service-ports ml \
  mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db --host 0.0.0.0
# open http://localhost:5000
```

MLflow records parameters (including `dataset_version`), per-split metrics, training durations and every
artifact. Telemetry is disabled.

## Serving

Models are loaded inside the API process, verified against their SHA-256 checksums first, and run on the
CPU: ONNX Runtime for the neural networks, scikit-learn for the rest. `/readyz` reports `models: ok` only
when every installed artifact verifies. Each inference call runs in a worker pool with a timeout
(`ML_INFERENCE_TIMEOUT_SECONDS`, default 20 s) and returns HTTP 504 `inference_timeout` if it is exceeded.
Every prediction stores the model name, version and variant that produced it.

**Why there is no separate inference service.** The models are small (the largest is about 0.5 MB). On the
reference laptop's CPU with 4 threads, a 60-second recording takes 5 to 12 ms for activity recognition and
about 120 ms for a fall scan. Requests are user-triggered rather than streaming,
and the API needs the same feature code anyway. A separate service would add a network hop, a second
deployment and a second authentication boundary for patient data, with no throughput benefit at this scale.
The boundary is already clean: inference only goes through `app/ml/runtime.py` and the `healthmax_ml`
package. If load grows, or GPU serving or streaming device data is needed, that module is where a remote
client would plug in.

**Resource limits** (`docker-compose.yml`, `deploy.resources.limits`): database 2 CPUs / 2 GB, Redis 0.5 /
256 MB, object store 1 / 1 GB, backend 4 / 4 GB, frontend 1 / 1 GB, ML training 8 / 12 GB. The GPU is only
attached through `docker-compose.gpu.yml`; nothing in the app requires CUDA.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/v1/ml/activity/predict` | Activity per window, with timestamps and model provenance |
| POST | `/api/v1/ml/fall/predict` | Fall-like candidates; recorded ones are `pending_review` |
| POST | `/api/v1/ml/anomaly/analyze` | Personal-baseline analysis |
| GET | `/api/v1/ml/anomaly/history` | Previous analyses |
| GET | `/api/v1/ml/models` | Installed models with metadata |
| GET | `/api/v1/ml/models/{model_id}` | One model card (`har`, `fall`, `anomaly`), optional `?version=` |
| GET | `/api/v1/ml/evaluations` | Model comparisons, stream results, planted-episode report |

The older paths (`/activity/*`, `/fall-detection/*`, `/anomaly/*`) still work. In the web app, the
**Model performance** and **Model evaluation** pages read these endpoints.

## Tests

```bash
docker compose --profile ml run --rm ml pytest                        # ML package, no datasets needed
docker compose --profile test run --rm backend-test pytest            # API incl. ML endpoints
```

The ML tests cover subject-split leakage detection, no look-ahead in the rolling baselines, reproducibility
(same seed, same predictions), metric correctness against hand-computed values, baseline comparison, CPU
fallback, ONNX parity, the CUDA check and the UP-Fall loader (against a fixture in the published CSV layout).
The backend ML API tests build small, real model artifacts in a temporary store, so they don't depend on the
trained models. CI also verifies the checksums of the committed artifacts.
