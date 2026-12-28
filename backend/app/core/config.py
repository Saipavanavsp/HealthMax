"""Application settings loaded from environment variables.

All secrets come from the environment (or a local, git-ignored `.env`).
Nothing sensitive has a usable default: `JWT_SECRET_KEY` is required.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_SECRETS = {"changeme", "change-me", "secret", "dev-secret"}
# Fragments of the placeholder values in .env.example and of well-known defaults. A staging or production secret
# containing one of these is a template value that was never replaced.
_PLACEHOLDER_FRAGMENTS = ("change-this", "changeme", "change-me", "placeholder", "example", "ci-only")


class Settings(BaseSettings):
    # Root .env (shared with docker compose) first, then an optional backend/.env override.
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore")

    app_name: str = "HealthMax AI"
    environment: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"
    log_json: bool = True

    # Database / cache
    database_url: str = "postgresql+psycopg://healthmax:healthmax@localhost:5432/healthmax"
    database_echo: bool = False
    # Connection pool (PostgreSQL). One API process: pool + overflow bounds its connections; keep the total of all
    # processes below the server's max_connections (100 by default) minus the checkpoint pool (8) and admin needs.
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout_seconds: float = Field(default=10.0, ge=1.0, le=120.0)  # wait for a free connection, then 503
    db_pool_recycle_seconds: int = Field(default=1800, ge=60, le=86_400)  # replace connections older than this
    db_connect_timeout_seconds: int = Field(default=5, ge=1, le=60)
    # Server-side limit for any single statement (0 = none). Long analytics run in background jobs within this.
    db_statement_timeout_ms: int = Field(default=60_000, ge=0, le=3_600_000)
    redis_url: str | None = None

    # Auth
    jwt_secret_key: str = Field(min_length=32)
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    jwt_issuer: str = "healthmax-api"
    access_token_expire_minutes: int = Field(default=15, ge=1, le=120)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=30)
    session_absolute_max_days: int = Field(default=30, ge=1, le=90)
    refresh_cookie_name: str = "hm_refresh"
    cookie_secure: bool = True
    cookie_samesite: Literal["strict", "lax"] = "strict"
    max_failed_logins: int = Field(default=5, ge=1)
    lockout_minutes: int = Field(default=15, ge=1)
    allow_professional_self_registration: bool = True
    # Unverified (self-registered) professionals get read access only when a patient grants it; write access
    # (recording readings, thresholds, approving reports for the patient) needs an administrator's verification.
    # Off for local development; required in staging and production.
    require_verified_professionals: bool = False

    # ML: directory with versioned model artifacts (see ml/healthmax_ml/models/registry.py).
    # Defaults to the repository's ml/models/artifacts; the Docker image sets /app/ml-artifacts.
    ml_model_dir: str = str(Path(__file__).resolve().parents[3] / "ml" / "models" / "artifacts")
    ml_max_samples: int = Field(default=60_000, ge=1000)
    ml_inference_timeout_seconds: float = Field(default=20.0, ge=1.0, le=300.0)

    # Object storage for uploaded documents (private; never served publicly).
    storage_backend: Literal["local", "s3"] = "local"
    storage_local_dir: str = str(Path(__file__).resolve().parents[3] / "storage")
    s3_endpoint_url: str | None = None  # e.g. http://objectstore:8333; unset for AWS S3
    # Endpoint browsers use for presigned downloads (the internal hostname is not reachable from a browser).
    s3_public_endpoint_url: str | None = None
    s3_bucket: str = "healthmax-documents"
    s3_region: str = "us-east-1"
    s3_access_key_id: SecretStr | None = None
    s3_secret_access_key: SecretStr | None = None
    s3_server_side_encryption: str | None = None  # "AES256" or "aws:kms" on AWS
    s3_presign_seconds: int = Field(default=300, ge=30, le=3600)

    # Documents / RAG
    document_max_mb: int = Field(default=20, ge=1, le=100)
    document_max_pages: int = Field(default=300, ge=1, le=2000)
    # Embeddings. fastembed (ONNX, CPU) is the default; sentence_transformers uses CUDA when available (optional
    # install, requirements-gpu.txt); ollama uses a local Ollama embedding model (e.g. nomic-embed-text);
    # hash = deterministic bag-of-words vectors for tests. EMBEDDING_DIM is checked against the model's output.
    embedding_provider: Literal["fastembed", "sentence_transformers", "ollama", "hash"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = Field(default=384, ge=8, le=4096)
    embedding_cache_dir: str | None = None
    embedding_device: Literal["auto", "cpu", "cuda"] = "auto"  # sentence_transformers only
    embedding_batch_size: int = Field(default=32, ge=1, le=512)
    embedding_base_url: str | None = None  # ollama provider; defaults to LLM_BASE_URL
    rag_top_k: int = Field(default=6, ge=1, le=20)
    # Calibrated for bge-small-en-v1.5 with app/ml/calibrate_rag.py: relevant >= 0.66, unrelated <= 0.53.
    rag_min_similarity: float = Field(default=0.60, ge=0.0, le=1.0)
    rag_process_inline: bool = False  # process uploads synchronously (tests)
    # Retrieval: semantic (pgvector cosine), keyword (PostgreSQL full-text) or hybrid (Reciprocal Rank Fusion).
    rag_retrieval_mode: Literal["semantic", "keyword", "hybrid"] = "hybrid"
    rag_candidates: int = Field(default=30, ge=5, le=200)  # per retriever, before fusion
    rag_rrf_k: int = Field(default=60, ge=1, le=1000)
    # A keyword match may be kept slightly below the semantic threshold (it matched the question's exact terms).
    rag_keyword_similarity_margin: float = Field(default=0.08, ge=0.0, le=0.5)
    rag_rerank: bool = False  # cross-encoder re-ranking of the fused candidates (CPU, ~80 MB model)
    rag_rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    rag_rerank_min_score: float = 0.0  # raw cross-encoder logit; above 0 = more likely relevant than not
    rag_history_turns: int = Field(default=3, ge=0, le=10)  # earlier questions used to resolve follow-ups
    # Document processing jobs (background worker pool in the API process).
    document_workers: int = Field(default=2, ge=1, le=16)
    document_processing_timeout_seconds: int = Field(default=900, ge=10, le=7200)
    document_max_attempts: int = Field(default=3, ge=1, le=10)  # transient failures only
    chunk_size: int = Field(default=1000, ge=200, le=8000)  # characters
    chunk_overlap: int = Field(default=150, ge=0, le=2000)
    # OCR fallback (Tesseract) for pages with too little extractable text.
    ocr_enabled: bool = True
    ocr_language: str = "eng"
    ocr_min_text_chars: int = Field(default=25, ge=0, le=2000)
    ocr_dpi: int = Field(default=300, ge=72, le=600)
    ocr_page_timeout_seconds: int = Field(default=60, ge=5, le=600)

    # Lab report vs device comparison. These are DISPLAY SETTINGS that decide when a difference is pointed out
    # to the user - they are not medical limits and say nothing about whether a value is healthy.
    report_compare_window_minutes: int = Field(default=30, ge=1, le=720)  # device reading must be this close
    report_compare_glucose_percent: float = Field(default=15.0, ge=0.1, le=100.0)  # notify at this % difference
    report_compare_heart_rate_bpm: float = Field(default=10.0, ge=0.1, le=100.0)
    report_compare_blood_pressure_mmhg: float = Field(default=10.0, ge=0.1, le=100.0)
    report_compare_spo2_points: float = Field(default=3.0, ge=0.1, le=50.0)
    report_compare_temperature_c: float = Field(default=0.5, ge=0.05, le=10.0)
    report_compare_respiratory_rate: float = Field(default=4.0, ge=0.1, le=50.0)
    report_compare_weight_percent: float = Field(default=2.0, ge=0.1, le=100.0)  # weight matches the same day

    # My Devices file import (CSV or Apple Health export.zip / export.xml). The upload is streamed to a temporary
    # file (deleted after the request) and never kept. Zip safety: declared and actual uncompressed size, and the
    # compression ratio of every entry, are checked before and while reading.
    device_import_max_mb: int = Field(default=250, ge=1, le=2048)
    device_import_max_uncompressed_mb: int = Field(default=2048, ge=1, le=16384)
    device_import_max_ratio: int = Field(default=200, ge=2, le=10000)
    device_import_max_csv_mb: int = Field(default=5, ge=1, le=100)

    # LLM provider. "none" = extractive answers only (quoted passages, no generated text).
    llm_provider: Literal["none", "ollama", "anthropic", "openai", "fake"] = "none"
    llm_model: str = "qwen3:8b"
    # Other models a user may pick per question (comma-separated, same provider), e.g. "llama3.1:latest".
    llm_alternative_models: str = ""
    llm_base_url: str | None = None  # Ollama: http://localhost:11434; OpenAI-compatible servers: their /v1 URL
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    llm_temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    llm_max_tokens: int = Field(default=900, ge=64, le=8192)
    llm_timeout_seconds: int = Field(default=120, ge=5, le=600)
    # Cloud providers receive question text and retrieved passages. Patient documents are only sent to an
    # external provider when the operator has confirmed the necessary agreements (e.g. a BAA) are in place.
    llm_external_processing_approved: bool = False

    # Multi-agent orchestration (LangGraph). "inline" runs a workflow inside the request (tests); "background"
    # runs it in a bounded worker pool and the client polls GET /agents/runs/{id}.
    agent_execution: Literal["background", "inline"] = "background"
    # Re-queue running/queued workflows at startup. Safe with one backend process; disable when replicas share a DB.
    agent_recover_on_startup: bool = True
    # Multi-replica work ownership (P7-19 / P7-23): a worker's claim on a workflow or document job lasts this long
    # and is renewed by a heartbeat; every replica sweeps for expired claims and takes the work over.
    work_lease_seconds: int = Field(default=90, ge=15, le=3600)
    work_sweep_interval_seconds: float = Field(default=30.0, ge=1.0, le=3600.0)
    agent_max_concurrent_runs: int = Field(default=4, ge=1, le=32)
    agent_run_timeout_seconds: int = Field(default=300, ge=10, le=3600)  # whole workflow
    agent_tool_timeout_seconds: float = Field(default=60.0, ge=0.1, le=600.0)  # one tool call (LLM tools: +LLM timeout)
    agent_tool_max_attempts: int = Field(default=3, ge=1, le=6)  # transient failures only
    agent_retry_backoff_seconds: float = Field(default=0.5, ge=0.0, le=30.0)
    # Where workflow checkpoints live. auto = PostgreSQL when DATABASE_URL is PostgreSQL, else process memory.
    agent_checkpointer: Literal["auto", "postgres", "memory"] = "auto"
    agent_timeout_seconds: float = Field(default=180.0, ge=1.0, le=1800.0)  # one agent (all its tool calls)
    agent_max_parallel_agents: int = Field(default=3, ge=1, le=8)  # agents running at once within one workflow
    # The local LLM shares one GPU with the embedding/ML models: serialise LLM calls across all workflows.
    agent_max_concurrent_llm_calls: int = Field(default=1, ge=1, le=16)
    agent_circuit_failures: int = Field(default=5, ge=1, le=100)  # consecutive transient failures -> open
    agent_circuit_cooldown_seconds: float = Field(default=30.0, ge=1.0, le=3600.0)
    agent_report_retries: int = Field(default=1, ge=0, le=3)  # safety-driven regenerations of a report
    agent_approval_ttl_hours: float = Field(default=72.0, ge=0.01, le=720.0)  # unanswered approvals expire
    agent_retention_days: int = Field(default=180, ge=1, le=3650)  # finished runs and traces are deleted after
    agent_intent_llm_fallback: bool = False  # ask the LLM only when the rule-based intent is unclear
    agent_safety_llm_check: bool = True  # extra (stricter-only) LLM review of generated text, when an LLM is allowed
    # External research providers send the research question to a third party; off unless explicitly approved.
    agent_external_research_provider: Literal["none", "pubmed"] = "none"
    agent_external_research_approved: bool = False
    agent_external_research_timeout_seconds: float = Field(default=10.0, ge=1.0, le=60.0)

    # Tracing. OpenTelemetry spans carry ids, names, statuses and timings only. "none" keeps spans in-process (no
    # export); "console" prints them; "otlp" sends them to OTEL_EXPORTER_OTLP_ENDPOINT (run your own local
    # collector); "memory" is for tests. LangSmith tracing is disabled unless LANGSMITH_TRACING_APPROVED=true.
    otel_exporter: Literal["none", "console", "otlp", "memory"] = "none"
    otel_exporter_otlp_endpoint: str | None = None
    otel_service_name: str = "healthmax-api"
    langsmith_tracing_approved: bool = False

    @field_validator(
        "redis_url",
        "s3_endpoint_url",
        "s3_public_endpoint_url",
        "s3_access_key_id",
        "s3_secret_access_key",
        "s3_server_side_encryption",
        "embedding_cache_dir",
        "llm_base_url",
        "embedding_base_url",
        "otel_exporter_otlp_endpoint",
        "anthropic_api_key",
        "openai_api_key",
        "metrics_token",
        mode="before",
    )
    @classmethod
    def _blank_is_none(cls, v: object) -> object:
        """`KEY=` in an env file means "not set", not an empty secret."""
        return None if isinstance(v, str) and v.strip() == "" else v

    @property
    def llm_models(self) -> list[str]:
        """The default answer model first, then the configured alternatives."""
        extra = [m.strip() for m in self.llm_alternative_models.split(",") if m.strip()]
        return list(dict.fromkeys([self.llm_model, *extra]))

    @property
    def llm_is_external(self) -> bool:
        return self.llm_provider in ("anthropic", "openai")

    # HTTP
    cors_origins: str = "http://localhost:3000"
    # Host headers the API answers to (comma-separated; "*" = any). Staging and production must list their hosts:
    # the public API host if any, and "backend" (the internal name the frontend proxy and Prometheus use).
    allowed_hosts: str = "*"
    # Bearer token for GET /metrics. Required in staging and production; when unset elsewhere, /metrics is open
    # (local development). The endpoint is not proxied by the frontend either way.
    metrics_token: SecretStr | None = None
    # Trust X-Forwarded-For only behind your own reverse proxy that APPENDS the client address. The client IP is
    # the entry that many hops from the right (1 = the address your outermost proxy appended). Never the left-most
    # entry, which the client controls.
    trust_proxy_headers: bool = False
    trusted_proxy_hops: int = Field(default=1, ge=1, le=5)

    # Rate limiting (requests per sliding window per client IP; PR1-05)
    rate_limit_enabled: bool = True
    rate_limit_auth_requests: int = 10
    rate_limit_auth_window_seconds: int = 60
    # E-mail verification / password-reset requests: per client IP and, separately, per target address.
    rate_limit_email_requests: int = Field(default=5, ge=1, le=1000)
    rate_limit_email_window_seconds: int = Field(default=900, ge=60, le=86_400)

    # E-mail verification and password reset (P7-10). Required (and SMTP with TLS) in staging and production.
    require_email_verification: bool = False
    email_verification_ttl_hours: int = Field(default=24, ge=1, le=168)
    password_reset_ttl_minutes: int = Field(default=30, ge=5, le=240)
    email_change_ttl_minutes: int = Field(default=60, ge=5, le=1440)
    # The browser origin used in e-mail links (the token travels in the URL fragment, which browsers never send to a
    # server, so it does not reach proxy or access logs).
    app_public_url: str = "http://localhost:3000"
    # none: no e-mail (requests are accepted but nothing is sent; logged as mail.unavailable).
    # memory: kept in process (tests). file: one .eml file per message in MAIL_FILE_DIR (local development sink).
    # smtp: a real provider (deployed environments; TLS required).
    mail_backend: Literal["none", "memory", "file", "smtp"] = "none"
    mail_from: str = "HealthMax <no-reply@localhost>"
    mail_file_dir: str = str(Path(__file__).resolve().parents[3] / "storage" / "mail-sink")
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65_535)
    smtp_security: Literal["starttls", "tls"] = "starttls"  # no plaintext option
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_timeout_seconds: float = Field(default=10.0, ge=1.0, le=60.0)

    @field_validator("smtp_host", "smtp_username", "smtp_password", mode="before")
    @classmethod
    def _blank_mail_is_none(cls, v: object) -> object:
        return None if isinstance(v, str) and v.strip() == "" else v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_host_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()] or ["*"]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def is_deployed(self) -> bool:
        """Staging or production: the strict configuration rules apply."""
        return self.environment in ("production", "staging")

    @model_validator(mode="after")
    def _validate_production(self) -> Settings:
        if self.jwt_secret_key.lower() in _INSECURE_SECRETS:
            raise ValueError("JWT_SECRET_KEY is a known insecure value")
        if self.is_deployed:
            problems = []
            if self.debug:
                problems.append("DEBUG must be false")
            if not self.cookie_secure:
                problems.append("COOKIE_SECURE must be true")
            if "*" in self.cors_origin_list:
                problems.append("CORS_ORIGINS must not contain '*'")
            if not self.require_verified_professionals:
                problems.append("REQUIRE_VERIFIED_PROFESSIONALS must be true")
            if not self.redis_url:
                problems.append("REDIS_URL must be set (shared rate limits and live updates)")
            if "*" in self.allowed_host_list:
                problems.append("ALLOWED_HOSTS must list the API's host names, not '*'")
            if self.metrics_token is None or len(self.metrics_token.get_secret_value()) < 24:
                problems.append("METRICS_TOKEN must be set (at least 24 characters)")
            if self.storage_backend == "s3" and (self.s3_access_key_id is None or self.s3_secret_access_key is None):
                problems.append("S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY must be set for STORAGE_BACKEND=s3")
            # P7-10: accounts must prove control of their address; links must use HTTPS; mail must leave over TLS.
            if not self.require_email_verification:
                problems.append("REQUIRE_EMAIL_VERIFICATION must be true")
            if self.mail_backend != "smtp" or not self.smtp_host:
                problems.append("MAIL_BACKEND must be smtp with SMTP_HOST set (e-mail verification and password reset)")
            if not self.app_public_url.startswith("https://"):
                problems.append("APP_PUBLIC_URL must be an https:// origin")
            # Template values from .env.example (or CI) left in place. Names only; values are never printed.
            s3_secret, metrics, smtp_pw = self.s3_secret_access_key, self.metrics_token, self.smtp_password
            secrets = {
                "JWT_SECRET_KEY": self.jwt_secret_key,
                "DATABASE_URL password": _url_password(self.database_url),
                "REDIS_URL password": _url_password(self.redis_url or ""),
                "S3_SECRET_ACCESS_KEY": s3_secret.get_secret_value() if s3_secret else "",
                "METRICS_TOKEN": metrics.get_secret_value() if metrics else "",
                "SMTP_PASSWORD": smtp_pw.get_secret_value() if smtp_pw else "",
            }
            placeholders = [name for name, value in secrets.items() if _looks_like_placeholder(value)]
            if placeholders:
                problems.append("placeholder or development secrets in " + ", ".join(placeholders))
            if problems:
                raise ValueError(f"Unsafe {self.environment} configuration: " + "; ".join(problems))
        return self


def _url_password(url: str) -> str:
    """The password part of a connection URL ('' when there is none)."""
    from urllib.parse import urlsplit

    try:
        return urlsplit(url.replace("postgresql+psycopg://", "postgresql://", 1)).password or ""
    except ValueError:
        return ""


def _looks_like_placeholder(value: str) -> bool:
    v = value.strip().lower()
    return bool(v) and (v in _INSECURE_SECRETS or any(f in v for f in _PLACEHOLDER_FRAGMENTS))


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
