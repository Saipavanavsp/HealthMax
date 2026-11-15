from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.cli import main
from app.tests.conftest import DEFAULT_PASSWORD


def test_create_admin_then_login(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HEALTHMAX_ADMIN_PASSWORD", DEFAULT_PASSWORD)
    assert main(["create-admin", "--email", "Root@Example.org", "--name", "Root"]) == 0
    r = client.post("/api/v1/auth/login", json={"email": "root@example.org", "password": DEFAULT_PASSWORD})
    assert r.status_code == 200
    assert r.json()["user"]["role"] == "admin"
    assert main(["create-admin", "--email", "root@example.org"]) == 1  # duplicate


def test_create_admin_rejects_emails_the_api_would_reject(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HEALTHMAX_ADMIN_PASSWORD", DEFAULT_PASSWORD)
    assert main(["create-admin", "--email", "admin@healthmax.local"]) == 2
    assert main(["create-admin", "--email", "not-an-email"]) == 2


def test_create_admin_rejects_weak_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HEALTHMAX_ADMIN_PASSWORD", "short")
    assert main(["create-admin", "--email", "a@example.org"]) == 2
