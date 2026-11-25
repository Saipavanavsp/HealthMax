"""FastAPI application factory."""

from __future__ import annotations

import hmac
import threading
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api.v1.router import api_router
from app.core import leases, metrics
from app.core.config import get_settings
from app.core.exceptions import AppError, error_response
from app.core.logging import configure_logging, get_logger
from app.db.session import connected_role_is_superuser, get_engine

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


_probe_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="health-probe")
_PROBE_DEADLINE_S = 3.0


def _run_checks(checks: dict[str, Callable[[], str]], deadline_s: float = _PROBE_DEADLINE_S) -> dict[str, str]:
    """Runs dependency probes concurrently under one hard deadline. Driver timeouts do not cover everything (Phase 9:
    with the object store stopped, resolving its container name took ~8 s), and health endpoints must answer fast.
    A probe still running at the deadline is reported as ``error: Timeout``."""
    futures = {name: _probe_pool.submit(fn) for name, fn in checks.items()}
    end = time.monotonic() + deadline_s
    out: dict[str, str] = {}
    for name, future in futures.items():
        try:
            out[name] = future.result(timeout=max(0.0, end - time.monotonic()))
        except FutureTimeout:
            out[name] = "error: Timeout"
    return out


def _check_database() -> str:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return "ok"
    except Exception as exc:  # noqa: BLE001
        return f"error: {type(exc).__name__}"


def _check_redis(url: str) -> str:
    try:
        import redis

        redis.Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1).ping()
        return "ok"
    except Exception as exc:  # noqa: BLE001
        return f"error: {type(exc).__name__}"


def _check_storage() -> str:
    try:
        from app.storage import get_storage

        ping = getattr(get_storage(), "ping", None)
        if ping is not None:
            ping()
        return "ok"
    except Exception as exc:  # noqa: BLE001
        return f"error: {type(exc).__name__}"


def _check_checkpoints() -> str:
    try:
        from app.agents import graph as graph_mod

        saver = graph_mod.checkpointer()
        saver.get_tuple({"configurable": {"thread_id": "readyz", "checkpoint_ns": ""}})  # round trip, not just init
        return "ok"
    except Exception as exc:  # noqa: BLE001
        return f"error: {type(exc).__name__}"


_dep_cache: tuple[float, dict[str, str]] = (0.0, {})
_dep_lock = threading.Lock()


def _dependency_status(max_age: float = 15.0) -> dict[str, str]:
    """Dependency checks for the metrics endpoint, cached so frequent scrapes don't load the dependencies. Includes
    the LLM, which is deliberately NOT part of readiness (the API degrades to quote-only answers without it)."""
    global _dep_cache
    with _dep_lock:
        if time.monotonic() - _dep_cache[0] < max_age:
            return _dep_cache[1]
        from app.rag import llm

        out = _run_checks({**_readiness_checks(), "llm": llm.ping})
        _dep_cache = (time.monotonic(), out)
        return out


def _readiness_checks() -> dict[str, Callable[[], str]]:
    s = get_settings()
    checks: dict[str, Callable[[], str]] = {"database": _check_database}
    if s.redis_url:
        url = s.redis_url
        checks["redis"] = lambda: _check_redis(url)
    checks["storage"] = _check_storage
    checks["models"] = _models_check
    checks["agent_checkpoints"] = _check_checkpoints
    return checks


def _register_gauges(environment: str) -> None:
    from app.core import metrics
    from app.db.session import pool_status

    def deps() -> dict[tuple[str, ...], float]:
        return {(k,): 1.0 if v in ("ok", "disabled", "external") else 0.0 for k, v in _dependency_status().items()}

    def pool() -> dict[tuple[str, ...], float]:
        return {(k,): float(v) for k, v in pool_status(get_engine()).items()}

    def queues() -> dict[tuple[str, ...], float]:
        from app.agents import runner
        from app.rag import jobs

        return {("documents",): float(jobs.queue_depth()), ("agents",): float(runner.queue_depth())}

    def models() -> dict[tuple[str, ...], float]:
        from app.ml import runtime as ml_runtime

        return {
            (m["name"], str((m.get("metadata") or {}).get("version", "unavailable"))): 1.0 if m["available"] else 0.0
            for m in ml_runtime.model_overview()
        }

    metrics.register_gauge("healthmax_dependency_up", "Dependency reachable (1) or not (0).", ("dependency",), deps)
    metrics.register_gauge("healthmax_db_pool_connections", "SQLAlchemy pool counters.", ("state",), pool)
    metrics.register_gauge("healthmax_background_queue_depth", "Jobs waiting for a worker.", ("kind",), queues)
    metrics.register_gauge("healthmax_ml_model_info", "Installed ML model versions.", ("model", "version"), models)
    metrics.register_gauge(
        "healthmax_build_info",
        "Build information.",
        ("version", "environment"),
        lambda: {(__version__, environment): 1.0},
    )


def _check_database_role() -> None:
    """Least privilege (Phase 9): staging and production refuse to run as a PostgreSQL superuser; elsewhere warn."""
    s = get_settings()
    try:
        superuser = connected_role_is_superuser(get_engine())
    except Exception as exc:
        if s.is_deployed:  # fail safe: an unverifiable role is not accepted in a deployed environment
            raise RuntimeError(f"Could not verify the database role at startup ({type(exc).__name__}).") from exc
        log.warning("db.role_check_failed", error_type=type(exc).__name__)
        return
    if superuser:
        if s.is_deployed:
            raise RuntimeError(
                "The API is connected to PostgreSQL as a superuser. Use the least-privilege application role "
                "(see docs/phase9-deployment-guide.md)."
            )
        log.warning("db.superuser_connection", environment=s.environment)


_sweeper: leases.Sweeper | None = None


def _sweep() -> None:
    """Every replica, periodically: take over background work whose owner stopped (expired lease; P7-23)."""
    s = get_settings()
    if not s.rag_process_inline:
        from app.rag import jobs

        jobs.recover()
    if s.agent_recover_on_startup and s.agent_execution != "inline":
        from app.agents import runner

        runner.recover_interrupted()


def _start_sweeper() -> None:
    global _sweeper
    s = get_settings()
    if s.rag_process_inline and s.agent_execution == "inline":
        return  # tests: nothing runs in the background
    _sweeper = leases.Sweeper(s.work_sweep_interval_seconds, _sweep)
    _sweeper.start()


def _shutdown() -> None:
    """Graceful stop: cancel queued background work (re-queued at the next start), close pools."""
    from app.agents import graph as graph_mod
    from app.agents import runner
    from app.rag import jobs

    global _sweeper
    if _sweeper is not None:
        _sweeper.stop()
        _sweeper = None
    for name, fn in (
        ("documents", jobs.shutdown),
        ("agents", runner.shutdown),
        ("leases", leases.shutdown),
        ("checkpoints", graph_mod.close),
    ):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - shutdown continues with the next resource
            log.warning("shutdown.step_failed", step=name, error_type=type(exc).__name__)
    get_engine().dispose()
    log.info("app.shutdown")


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Startup: re-queue document processing/deletion interrupted by a restart (background mode only)."""
    _check_database_role()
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
    _start_sweeper()
    yield
    _shutdown()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json, service="healthmax-api", environment=settings.environment)
    _register_gauges(settings.environment)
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

    if settings.allowed_host_list != ["*"]:
        # Host-header validation (required outside development; see config validation). Health checks inside the
        # container use localhost, so it must be in ALLOWED_HOSTS.
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)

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
        elapsed = time.perf_counter() - start
        duration_ms = round(elapsed * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        for k, v in _SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if request.url.path.startswith(settings.api_v1_prefix):
            response.headers.setdefault("Cache-Control", "no-store")
        # The route TEMPLATE (e.g. /api/v1/documents/{document_id}) keeps identifiers out of metrics labels.
        matched = request.scope.get("route")
        route = getattr(matched, "path", None) or "unmatched"
        prefix = settings.api_v1_prefix
        if route != "unmatched" and request.url.path.startswith(prefix) and not route.startswith(prefix):
            route = prefix + route  # the matched route's path is relative to the included API router
        category = metrics.error_category(response.status_code)
        if route != "/metrics":
            metrics.http_requests.inc(method=request.method, route=route, status=str(response.status_code))
            metrics.http_duration.observe(elapsed, method=request.method, route=route)
            if category:
                metrics.http_errors.inc(category=category)
        # Path only (no query string) - query params may carry identifiers.
        log.info(
            "http.request",
            method=request.method,
            path=request.url.path,
            route=route,
            status=response.status_code,
            duration_ms=duration_ms,
            request_id=request_id,
            **({"error_category": category} if category else {}),
        )
        return response

    _register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.get("/healthz", tags=["system"], include_in_schema=True)
    def liveness() -> dict[str, str]:
        """Process is up."""
        return {"status": "ok", "version": __version__}

    @app.get("/metrics", include_in_schema=False)
    def metrics_endpoint(request: Request) -> Response:
        """Prometheus metrics (operational counters only; no personal or health data). Bearer METRICS_TOKEN is
        required when configured (always in staging/production). Not proxied by the frontend; the reverse proxy
        does not route it publicly either (docs/phase9-production-architecture.md)."""
        token = settings.metrics_token
        if token is not None:
            supplied = request.headers.get("authorization", "")
            expected = f"Bearer {token.get_secret_value()}"
            if not hmac.compare_digest(supplied.encode(), expected.encode()):
                return _error(
                    request,
                    401,
                    "unauthorized",
                    "Metrics require a valid bearer token.",
                    headers={"WWW-Authenticate": "Bearer"},
                )
        return Response(metrics.render(), media_type="text/plain; version=0.0.4; charset=utf-8")

    @app.get("/readyz", tags=["system"])
    def readiness() -> JSONResponse:
        """Dependencies are reachable (database; Redis when configured)."""
        checks = _run_checks(_readiness_checks())
        ok = all(v == "ok" for v in checks.values())
        return JSONResponse(
            {"status": "ok" if ok else "degraded", "checks": checks},
            status_code=status.HTTP_200_OK if ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    return app


app = create_app()
