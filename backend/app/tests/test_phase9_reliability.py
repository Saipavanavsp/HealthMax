"""Phase 9: configuration validation, least-privilege database role, readiness and graceful shutdown."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings

_DEPLOYED = {
    "cookie_secure": True,
    "cors_origins": "https://app.example.org",
    "require_verified_professionals": True,
    "redis_url": "rediss://:synthetic-redis-pw-7Tz@redis.internal:6380/0",  # gitleaks:allow - synthetic test value
    # Explicit, like REDIS_URL: otherwise DATABASE_URL is inherited from the test process (PR #1 CI: CI's
    # "ci-only-password" is a placeholder the validator rightly refuses, so these tests failed only on GitHub).
    "database_url": "postgresql+psycopg://healthmax_app:synthetic-db-pw-3Kd@db.internal/healthmax",  # gitleaks:allow
    "allowed_hosts": "api.healthmax.internal",
    "metrics_token": "t" * 32,
    "jwt_secret_key": "k" * 48,
    # P7-10: verified addresses, e-mail over TLS, HTTPS links.
    "require_email_verification": True,
    "mail_backend": "smtp",
    "smtp_host": "smtp.provider.invalid",
    "app_public_url": "https://app.example.org",
}

_CI_PLACEHOLDER_DB = "postgresql+psycopg://healthmax:ci-only-password@localhost:5432/healthmax_test"  # gitleaks:allow


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_deployed_environments_accept_complete_configuration(environment: str) -> None:
    s = Settings(environment=environment, **_DEPLOYED)  # type: ignore[arg-type]
    assert s.is_deployed and s.allowed_host_list == ["api.healthmax.internal"]


@pytest.mark.parametrize(
    "ambient",
    [_CI_PLACEHOLDER_DB, "sqlite://", "postgresql+psycopg://healthmax:5f0c9a7e2b14d3@localhost:5432/healthmax_test"],
)
def test_deployed_validation_is_independent_of_the_test_database_url(
    monkeypatch: pytest.MonkeyPatch, ambient: str
) -> None:
    """Same outcome whatever DATABASE_URL the test process provides (CI placeholder, SQLite, a valid local URL)."""
    monkeypatch.setenv("DATABASE_URL", ambient)
    assert Settings(environment="staging", **_DEPLOYED).is_deployed  # type: ignore[arg-type]


def test_inherited_placeholder_database_password_is_still_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """The validator is not weakened: without an explicit URL, a placeholder password from the environment fails."""
    monkeypatch.setenv("DATABASE_URL", _CI_PLACEHOLDER_DB)
    without_db = {k: v for k, v in _DEPLOYED.items() if k != "database_url"}
    with pytest.raises(ValidationError) as e:
        Settings(environment="production", **without_db)  # type: ignore[arg-type]
    msg = str(e.value).split("[type=")[0]
    assert "DATABASE_URL password" in msg and "ci-only-password" not in msg


def test_placeholder_secrets_are_rejected_by_name_without_echoing_values() -> None:
    bad = {
        **_DEPLOYED,
        "jwt_secret_key": "please-change-this-to-a-long-random-value-0123456789",
        "redis_url": "redis://:changeme@redis:6379/0",
        "metrics_token": "example-metrics-token-value-000000",
    }
    with pytest.raises(ValidationError) as e:
        Settings(environment="staging", **bad)  # type: ignore[arg-type]
    msg = str(e.value).split("[type=")[0]  # the validator's message, not pydantic's echo of the input dict
    assert "JWT_SECRET_KEY" in msg and "REDIS_URL password" in msg and "METRICS_TOKEN" in msg
    assert "changeme" not in msg and "change-this" not in msg and "example-metrics" not in msg


def test_s3_credentials_required_when_deployed() -> None:
    with pytest.raises(ValidationError) as e:
        Settings(environment="production", storage_backend="s3", **_DEPLOYED)  # type: ignore[arg-type]
    assert "S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY must be set" in str(e.value)


def test_development_keeps_permissive_defaults() -> None:
    s = Settings(environment="development")  # type: ignore[arg-type]
    assert s.allowed_host_list == ["*"] and s.metrics_token is None and not s.is_deployed


@pytest.mark.parametrize(
    ("environment", "superuser", "raises"),
    [("production", True, True), ("staging", True, True), ("production", False, False), ("development", True, False)],
)
def test_superuser_database_role_refused_when_deployed(
    monkeypatch: pytest.MonkeyPatch, environment: str, superuser: bool, raises: bool
) -> None:
    import app.main as main_mod

    monkeypatch.setattr(
        main_mod,
        "get_settings",
        lambda: SimpleNamespace(is_deployed=environment != "development", environment=environment),
    )
    monkeypatch.setattr(main_mod, "connected_role_is_superuser", lambda _engine: superuser)
    if raises:
        with pytest.raises(RuntimeError, match="superuser"):
            main_mod._check_database_role()
    else:
        main_mod._check_database_role()


def test_unverifiable_role_fails_closed_only_when_deployed(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.main as main_mod

    def boom(_engine: object) -> bool:
        raise ConnectionError("database down")

    monkeypatch.setattr(main_mod, "connected_role_is_superuser", boom)
    monkeypatch.setattr(main_mod, "get_settings", lambda: SimpleNamespace(is_deployed=True, environment="production"))
    with pytest.raises(RuntimeError, match="Could not verify the database role"):
        main_mod._check_database_role()
    monkeypatch.setattr(main_mod, "get_settings", lambda: SimpleNamespace(is_deployed=False, environment="development"))
    main_mod._check_database_role()  # warns, does not block local development


def test_readiness_reports_storage(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    r = client.get("/readyz")
    assert r.status_code == 200 and r.json()["checks"]["storage"] == "ok"

    from app import storage

    class Unreachable:
        def ping(self) -> None:
            raise storage.StorageError("unreachable")

    monkeypatch.setattr(storage, "get_storage", lambda: Unreachable())
    r = client.get("/readyz")
    assert r.status_code == 503
    assert r.json()["checks"]["storage"] == "error: StorageError"  # error type only, no endpoint or credentials


def test_readiness_probes_have_a_hard_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading
    import time

    import app.main as main_mod

    release = threading.Event()

    def hangs() -> str:
        release.wait(10)
        return "ok"

    started = time.monotonic()
    out = main_mod._run_checks({"fast": lambda: "ok", "hangs": hangs}, deadline_s=0.5)
    elapsed = time.monotonic() - started
    release.set()
    assert out == {"fast": "ok", "hangs": "error: Timeout"}
    assert elapsed < 2.0


def _s3_error(code: str, status: int) -> Exception:
    from botocore.exceptions import ClientError

    return ClientError({"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}, "HeadBucket")


class _FakeS3:
    def __init__(self, head: Exception | None = None, create: Exception | None = None) -> None:
        self.head, self.create, self.created = head, create, False

    def head_bucket(self, Bucket: str) -> None:
        if self.head:
            raise self.head

    def create_bucket(self, Bucket: str) -> None:
        if self.create:
            raise self.create
        self.created = True


def _s3_storage(fake: _FakeS3) -> object:
    from app.storage import S3Storage

    st = S3Storage.__new__(S3Storage)  # no network: inject the fake client
    st.bucket, st.client, st.probe_client = "healthmax-documents", fake, fake
    return st


def test_missing_bucket_with_least_privilege_identity_fails_clearly() -> None:
    from app.storage import StorageError

    st = _s3_storage(_FakeS3(head=_s3_error("404", 404), create=_s3_error("AccessDenied", 403)))
    with pytest.raises(StorageError, match="storage-init"):
        st.ensure_bucket()  # type: ignore[attr-defined]


def test_existing_bucket_is_not_created_and_auth_errors_are_not_masked() -> None:
    from botocore.exceptions import ClientError

    ok = _FakeS3()
    _s3_storage(ok).ensure_bucket()  # type: ignore[attr-defined]
    assert ok.created is False
    denied = _FakeS3(head=_s3_error("403", 403))
    with pytest.raises(ClientError):
        _s3_storage(denied).ensure_bucket()  # type: ignore[attr-defined]
    assert denied.created is False  # a 403 is never treated as "bucket missing"


@pytest.mark.parametrize(("bogus_result", "ready"), [(_s3_error("403", 403), True), (None, False)])
def test_readiness_fails_if_the_store_accepts_invalid_credentials(
    monkeypatch: pytest.MonkeyPatch, bogus_result: Exception | None, ready: bool
) -> None:
    import boto3

    from app.storage import StorageError

    monkeypatch.setattr(boto3, "client", lambda *a, **k: _FakeS3(head=bogus_result))
    st = _s3_storage(_FakeS3())
    if ready:
        st.ping()  # type: ignore[attr-defined]
    else:
        with pytest.raises(StorageError, match="accepts invalid credentials"):
            st.ping()  # type: ignore[attr-defined]


def test_open_store_is_detected_right_after_host_boot(monkeypatch: pytest.MonkeyPatch) -> None:
    """Phase 9.3: time.monotonic() counts from host boot. The first check must run even when it is small, so an open
    store is caught in the start-up window (a 0.0 'last checked' default skipped it for the first 10 minutes)."""
    import time

    import boto3

    from app.storage import StorageError

    monkeypatch.setattr(time, "monotonic", lambda: 5.0)  # 5 s after the host booted
    monkeypatch.setattr(boto3, "client", lambda *a, **k: _FakeS3(head=None))  # the store accepts bogus credentials
    with pytest.raises(StorageError, match="accepts invalid credentials"):
        _s3_storage(_FakeS3()).ping()  # type: ignore[attr-defined]
    # ...and a store that enforces authentication is re-checked only after the interval, not on every probe.
    calls: list[int] = []

    def refusing(*a: object, **k: object) -> _FakeS3:
        calls.append(1)
        return _FakeS3(head=_s3_error("403", 403))

    monkeypatch.setattr(boto3, "client", refusing)
    st = _s3_storage(_FakeS3())
    st.ping()  # type: ignore[attr-defined]
    st.ping()  # type: ignore[attr-defined]
    assert len(calls) == 1


def test_api_container_gets_no_storage_admin_keys() -> None:
    from pathlib import Path

    yaml = pytest.importorskip("yaml")
    path = Path(__file__).resolve().parents[3] / "docker-compose.yml"
    if not path.exists():
        pytest.skip("docker-compose.yml not mounted (backend-only test container); runs in CI from the repository")
    compose = yaml.safe_load(path.read_text())
    for svc in ("backend", "migrate"):
        env = compose["services"][svc]["environment"]
        assert env["S3_ADMIN_ACCESS_KEY_ID"] == "" and env["S3_ADMIN_SECRET_ACCESS_KEY"] == "", svc
    assert "storage-init" in compose["services"]["backend"]["depends_on"]


def test_graceful_shutdown_closes_background_pools(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.main as main_mod
    from app.agents import graph, runner
    from app.rag import jobs

    calls: list[str] = []
    monkeypatch.setattr(jobs, "shutdown", lambda: calls.append("documents"))
    monkeypatch.setattr(runner, "shutdown", lambda: calls.append("agents"))

    def failing_close() -> None:
        calls.append("checkpoints")
        raise RuntimeError("pool already closed")

    monkeypatch.setattr(graph, "close", failing_close)
    main_mod._shutdown()  # one failing step does not stop the others or raise
    assert calls == ["documents", "agents", "checkpoints"]


def test_metrics_use_route_templates_not_identifiers(client: TestClient) -> None:
    doc_id = "3f0b8a52-8c0e-4c1e-9d55-2f7b5a9e1c11"
    client.get(f"/api/v1/documents/{doc_id}")  # 401 without a token; still counted
    client.get("/healthz")
    body = client.get("/metrics").text  # no METRICS_TOKEN outside staging/production
    assert 'route="/api/v1/documents/{document_id}"' in body and doc_id not in body
    assert 'healthmax_http_requests_total{method="GET",route="/healthz",status="200"}' in body
    assert 'healthmax_http_errors_total{category="auth"}' in body
    assert "healthmax_http_request_duration_seconds_bucket" in body
    for gauge in (
        "healthmax_dependency_up",
        "healthmax_db_pool_connections",
        "healthmax_background_queue_depth",
        "healthmax_ml_model_info",
        "healthmax_build_info",
    ):
        assert f"# TYPE {gauge} gauge" in body
    assert 'healthmax_dependency_up{dependency="database"} 1' in body
    assert 'route="/metrics"' not in body  # scrapes are not counted as traffic


def test_metrics_require_the_token_when_configured(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from pydantic import SecretStr

    import app.main as main_mod
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "metrics_token", SecretStr("m" * 32))
    app = main_mod.create_app()
    with TestClient(app) as c:
        assert c.get("/metrics").status_code == 401
        assert c.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
        r = c.get("/metrics", headers={"Authorization": "Bearer " + "m" * 32})
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")


def test_logs_redact_secret_fields_and_url_credentials() -> None:
    from app.core.logging import _redact

    out = _redact(
        None,
        "",
        {
            "event": "x",
            "metrics_token": "abc",
            "db_password": "abc",
            "input_tokens": 12,  # a count, not a secret
            "error": "connection to postgresql+psycopg://healthmax_app:s3cr3t-value@db:5432/healthmax failed",
        },
    )
    assert out["metrics_token"] == "[REDACTED]" and out["db_password"] == "[REDACTED]"
    assert out["input_tokens"] == 12
    assert "s3cr3t-value" not in out["error"] and "postgresql+psycopg://[REDACTED]@db:5432" in out["error"]


def test_request_log_has_operational_fields(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.main as main_mod
    from app.core.logging import _static_fields

    logs: list[dict] = []

    class Recorder:
        def info(self, event: str, **kw: object) -> None:
            logs.append(_static_fields("healthmax-api", "test")(None, "info", {"event": event, **kw}))  # type: ignore[arg-type]

        def __getattr__(self, _name: str) -> object:
            return lambda *a, **k: None

    monkeypatch.setattr(main_mod, "log", Recorder())
    client.get("/api/v1/users/me", headers={"X-Request-ID": "req-p9-1"})
    entry = next(e for e in logs if e.get("event") == "http.request" and e.get("request_id") == "req-p9-1")
    assert entry["service"] == "healthmax-api" and entry["environment"] == "test"
    assert entry["route"] == "/api/v1/users/me" and entry["status"] == 401 and entry["error_category"] == "auth"
    assert isinstance(entry["duration_ms"], float)
    assert "authorization" not in entry and "query" not in entry  # no headers or query strings logged


def test_prepare_runtime_is_idempotent(capsys: pytest.CaptureFixture[str]) -> None:
    from app.cli import main

    assert main(["prepare-runtime"]) == 0
    assert main(["prepare-runtime"]) == 0  # second run: nothing to create, still succeeds
    out = capsys.readouterr().out
    assert "Agent checkpoint tables: ready" in out


def test_background_pools_shut_down_and_restart() -> None:
    from app.rag import jobs

    pool = jobs._pool()
    assert jobs.queue_depth() == 0
    jobs.shutdown()
    assert jobs._executor is None and pool._shutdown
    assert jobs._pool() is not pool  # a later submit gets a fresh pool
    jobs.shutdown()
