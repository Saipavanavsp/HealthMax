# syntax=docker/dockerfile:1.7
# HealthMax AI training / evaluation environment. Build context: ./ml
# PyTorch comes from the CUDA 12.8 wheel index, which supports Blackwell GPUs (sm_120,
# e.g. RTX 50-series) and falls back to CPU automatically when no GPU is visible.
# Development/training image only (not part of the running stack; runs as root so the bind-mounted source and
# outputs stay editable). Base image pinned by digest; torch and every Python package pinned with hashes (E8).
FROM python:3.11-slim@sha256:07d4824036af339fa1b6ef769cc99d9c10a141769538b52b3b597c84f7a7b535
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg
WORKDIR /ml
COPY pyproject.toml build-tools.lock requirements.lock ./
# build-tools.lock: pip 26.3 and setuptools 81.0.0 (torch requires setuptools<82; two setuptools advisories fixed in
# >=83 remain, docs/supply-chain.md exception E9). requirements.lock carries torch 2.11.0+cu128 (CUDA 12.8 index, also
# CPU fallback) and every other package, each with its SHA-256. Dependencies only: the source is bind-mounted at
# runtime and installed editable by the entrypoint.
RUN pip install --require-hashes -r build-tools.lock \
 && pip install --require-hashes --no-deps -r requirements.lock \
 && mkdir healthmax_ml && touch healthmax_ml/__init__.py \
 && pip install --no-deps --no-build-isolation -e . \
 && pip check \
 && rm -rf healthmax_ml
# Debian security updates (Trivy: fixed zlib packages missing from the base image).
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*
# OMP_NUM_THREADS: scikit-learn's OpenMP code (HistGradientBoosting) is pathologically slow when it spreads
# over every logical CPU of a hybrid P/E-core laptop inside Docker (measured: 582 s vs ~2 s for one fit).
# MLflow telemetry is disabled so nothing about training runs leaves the machine.
ENV OMP_NUM_THREADS=8 MLFLOW_DISABLE_TELEMETRY=true DO_NOT_TRACK=1
CMD ["python", "-m", "healthmax_ml.check_env"]
