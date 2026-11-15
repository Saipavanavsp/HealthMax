"""FastAPI application factory."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import AppError, error_response
from app.core.logging import configure_logging, get_logger
from app.db.session import get_engine

log = get_logger("app")

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


_error = error_response


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error(request, exc.status_code, exc.code, exc.message, exc.details, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Strip submitted values ("input") so passwords / health data never echo back or get logged.
        details = [{"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
        return _error(request, 422, "validation_error", "Request validation failed.", details)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return _error(request, exc.status_code, code, str(exc.detail), headers=getattr(exc, "headers", None))

    @app.exception_handler(OperationalError)
    async def database_unavailable(request: Request, exc: OperationalError) -> JSONResponse:
        # Database restarting or unreachable (Phase 7 recovery testing): a retryable 503, not an opaque 500.
        log.warning("database_unavailable", path=request.url.path, error_type=type(exc.orig).__name__)
        return _error(
            request,
            503,
            "service_unavailable",
            "The service is temporarily unavailable. Please try again shortly.",
            headers={"Retry-After": "5"},
        )

    try:  # document storage (S3) unreachable: endpoint down, connection refused or timed out
        from botocore.exceptions import BotoCoreError

        @app.exception_handler(BotoCoreError)
        async def storage_unavailable(request: Request, exc: BotoCoreError) -> JSONResponse:
            log.warning("storage_unavailable", path=request.url.path, error_type=type(exc).__name__)
            return _error(
                request,
                503,
                "storage_unavailable",
                "Document storage is temporarily unavailable. Please try again shortly.",
                headers={"Retry-After": "10"},
            )
    except ImportError:  # pragma: no cover - local storage only
        pass

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_exception", path=request.url.path, error_type=type(exc).__name__)
        return _error(request, 500, "internal_error", "An unexpected error occurred.")


_models_ok: str | None = None


def _models_check() -> str:
    """Model artifacts present and checksum-verified (cached once healthy; artifacts are read-only)."""
    global _models_ok
    if _models_ok == "ok":
        return _models_ok
    try:
        from app.ml import runtime as ml_runtime

        store = ml_runtime.store()
        for name in ("har", "fall"):
            meta = store.metadata(name)
            for filename in meta["files"]:
                store.verified_path(name, filename)
        _models_ok = "ok"
    except Exception as exc:  # noqa: BLE001 - reported in the readiness payload
        return f"error: {type(exc).__name__}: {str(exc)[:120]}"
    return _models_ok


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Startup: re-queue document processing/deletion interrupted by a restart (background mode only)."""
    if not get_settings().rag_process_inline:
        try:
            from app.rag import jobs

            jobs.recover(startup=True)
        except Exception as exc:  # noqa: BLE001 - never block startup (e.g. database not migrated yet)
            log.warning("documents.recovery_failed", error_type=type(exc).__name__)
    try:  # agent workflows: close overdue approvals (never auto-approved) and apply retention
        from app.db.session import get_sessionmaker
        from app.services.agent_service import purge_expired
        from app.services.notification_service import purge_old

        with get_sessionmaker()() as db:
            purge_expired(db)
            purge_old(db)  # read notifications older than 90 days
    except Exception as exc:  # noqa: BLE001
        log.warning("agents.retention_failed", error_type=type(exc).__name__)
    s = get_settings()
    if s.agent_recover_on_startup and s.agent_execution != "inline":
        try:  # workflows interrupted by a restart continue from their checkpoint (Phase 7 recovery testing)
            from app.agents import runner

            runner.recover_interrupted()
        except Exception as exc:  # noqa: BLE001
            log.warning("agents.recovery_failed", error_type=type(exc).__name__)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    from app.core import telemetry
    from app.realtime import broker  # noqa: F401 - registers the publish-after-commit session hooks

    telemetry.guard_langsmith()  # no prompts or documents to an external tracing service unless approved

    app = FastAPI(
        lifespan=_lifespan,
        title=f"{settings.app_name} API",
        version=__version__,
        description=(
            "HealthMax AI decision-support and research platform API. "
            "Outputs are informational and are **not** medical diagnoses."
        ),
        # Interactive docs and the schema are for development; they are not served in production.
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None if settings.is_production else "/redoc",
        openapi_url=None if settings.is_production else "/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "Idempotency-Key"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next: Callable[[Request], Awaitable]) -> object:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if 0 < len(incoming) <= 64 and incoming.isascii() else uuid.uuid4().hex
        request.state.request_id = request_id
        structlog.contextvars.bind_contextvars(request_id=request_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.clear_contextvars()
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        for k, v in _SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if request.url.path.startswith(settings.api_v1_prefix):
            response.headers.setdefault("Cache-Control", "no-store")
        # Path only (no query string) - query params may carry identifiers.
        log.info(
            "http.request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration_ms=duration_ms,
            request_id=request_id,
        )
        return response

    _register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.get("/healthz", tags=["system"], include_in_schema=True)
    def liveness() -> dict[str, str]:
        """Process is up."""
        return {"status": "ok", "version": __version__}

    @app.get("/readyz", tags=["system"])
    def readiness() -> JSONResponse:
        """Dependencies are reachable (database; Redis when configured)."""
        checks: dict[str, str] = {}
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception as exc:  # noqa: BLE001
            checks["database"] = f"error: {type(exc).__name__}"
        if settings.redis_url:
            try:
                import redis

                redis.Redis.from_url(settings.redis_url, socket_timeout=1).ping()
                checks["redis"] = "ok"
            except Exception as exc:  # noqa: BLE001
                checks["redis"] = f"error: {type(exc).__name__}"
        checks["models"] = _models_check()
        try:
            from app.agents import graph as graph_mod

            saver = graph_mod.checkpointer()
            saver.get_tuple({"configurable": {"thread_id": "readyz", "checkpoint_ns": ""}})  # round trip, not just init
            checks["agent_checkpoints"] = "ok"
        except Exception as exc:  # noqa: BLE001
            checks["agent_checkpoints"] = f"error: {type(exc).__name__}"
        ok = all(v == "ok" for v in checks.values())
        return JSONResponse(
            {"status": "ok" if ok else "degraded", "checks": checks},
            status_code=status.HTTP_200_OK if ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    return app


app = create_app()
