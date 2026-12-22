# syntax=docker/dockerfile:1.7
# HealthMax AI backend (FastAPI). Build context: repository root (needs backend/ and ml/).
# Base images are pinned by digest (provenance; Phase 7 Stage 9). To take upstream security fixes, pull the tag,
# update the digest here, rebuild, run the test suite and re-scan (docs/supply-chain.md, "Dependency updates").
ARG PYTHON_IMAGE=python:3.11-slim@sha256:07d4824036af339fa1b6ef769cc99d9c10a141769538b52b3b597c84f7a7b535

FROM ${PYTHON_IMAGE} AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY backend/build-tools.lock backend/requirements.lock ./
COPY ml/pyproject.toml ./ml/pyproject.toml
COPY ml/healthmax_ml ./ml/healthmax_ml
# Inference-only ML dependencies (numpy, scikit-learn, onnxruntime) - no PyTorch in the API image.
# E8: every package comes from the hash-pinned requirements.lock (exact versions the test suite verified; pip refuses
# any file whose SHA-256 differs). The local ml package is built with the pinned setuptools and adds no dependencies.
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --require-hashes -r build-tools.lock \
 && /opt/venv/bin/pip install --require-hashes --no-deps -r requirements.lock \
 && /opt/venv/bin/pip install --no-deps --no-build-isolation ./ml \
 && /opt/venv/bin/pip check
# Bake the embedding and re-ranking models into the image so the API never downloads (or calls out) at runtime.
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
ARG RERANK_MODEL=Xenova/ms-marco-MiniLM-L-6-v2
RUN /opt/venv/bin/python -c "from fastembed import TextEmbedding; TextEmbedding('${EMBEDDING_MODEL}', cache_dir='/opt/embedding-cache')" \
 && /opt/venv/bin/python -c "from fastembed.rerank.cross_encoder import TextCrossEncoder; TextCrossEncoder('${RERANK_MODEL}', cache_dir='/opt/embedding-cache')" \
 && chmod -R a+rX,go-w /opt/embedding-cache  # readable (not writable) by the non-root runtime user

# Dev/test image: runtime deps + linters/test tools; source is bind-mounted at /app and /ml.
FROM ${PYTHON_IMAGE} AS dev
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# Tesseract OCR (English) for scanned pages.
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
 && rm -rf /var/lib/apt/lists/*
COPY backend/build-tools.lock backend/requirements-dev.lock ./
COPY ml/pyproject.toml /ml/pyproject.toml
COPY ml/healthmax_ml /ml/healthmax_ml
RUN pip install --require-hashes -r build-tools.lock \
 && pip install --require-hashes --no-deps -r requirements-dev.lock \
 && pip install --no-deps --no-build-isolation -e /ml \
 && pip check
ENV ML_MODEL_DIR=/ml/models/artifacts OMP_NUM_THREADS=4
CMD ["pytest"]

FROM ${PYTHON_IMAGE} AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    ML_MODEL_DIR=/app/ml-artifacts \
    OMP_NUM_THREADS=4 \
    EMBEDDING_CACHE_DIR=/opt/embedding-cache \
    HF_HUB_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1
# Debian security updates are applied at build time (Trivy found fixed zlib packages missing from the base image).
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --system app && useradd --system --gid app --home /app --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /opt/embedding-cache /opt/embedding-cache
# Packaging tools are not needed to run the API; removing them drops their CVEs (pip, setuptools and the copies of
# wheel / jaraco.context vendored inside them) and means nothing can be pip-installed into the running container.
RUN /opt/venv/bin/python -m pip uninstall -y -q setuptools wheel pip \
 && /usr/local/bin/python -m pip uninstall -y -q setuptools wheel pip
# Code, migrations and models are owned by root and read-only for the app user, so a compromised process cannot
# modify the application (the API writes only to the database, Redis, object storage and /tmp).
COPY --chown=root:root backend/alembic.ini ./
COPY --chown=root:root backend/migrations ./migrations
COPY --chown=root:root backend/app ./app
# Versioned, checksummed model artifacts (read-only at runtime).
COPY --chown=root:root ml/models/artifacts ./ml-artifacts
COPY --chown=root:root --chmod=755 backend/docker-entrypoint.sh ./
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).status==200 else 1)"
ENTRYPOINT ["./docker-entrypoint.sh"]
# No "--forwarded-allow-ips=*": uvicorn would then take the client address from any X-Forwarded-For header.
# uvicorn trusts forwarded headers only from FORWARDED_ALLOW_IPS (default 127.0.0.1); the app applies
# TRUST_PROXY_HEADERS / TRUSTED_PROXY_HOPS itself (see app/core/rate_limit.py).
# Keep-alive longer than the upstream proxy's idle reuse (Node's HTTP agent), otherwise the proxy can reuse a
# socket uvicorn just closed and the user gets a 500 (Phase 7 finding P7-17, seen as ECONNRESET under load).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-keep-alive", "75"]
