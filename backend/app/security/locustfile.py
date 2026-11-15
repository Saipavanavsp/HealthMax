# ruff: noqa: S311, SIM115  (load-test tooling: non-cryptographic randomness, short-lived file reads)
"""Locust load test (Phase 7). Synthetic accounts from ``load_seed.py``; traffic goes through the Next.js proxy.

    locust -f app/security/locustfile.py --host http://frontend:3000 --headless -u 25 -r 5 -t 120s \
        --csv app/security/results/load-u25

Mix (weights): monitoring reads 8, dashboard and notifications 6, health write 2, document search 2, agent workflow
without LLM 1, document question with the LLM 1 (rate-limited per IP by design), report with LLM overview 1 (agent
run limit 10/min per IP). HTTP 429 from those per-IP limits is recorded as "throttled", not as a failure, because
every Locust user shares one IP (as every browser behind the local Next.js proxy does).
"""

from __future__ import annotations

import json
import os
import random
import time
from datetime import UTC, datetime
from itertools import cycle
from typing import Any

from locust import HttpUser, between, events, task

_TOKENS = json.load(open(os.environ.get("LOAD_TOKENS", "app/security/results/load-tokens.json")))
_POOL = cycle(_TOKENS)
THROTTLED: dict[str, int] = {}


def _check(resp: Any, name: str, allow_429: bool = False) -> None:
    if resp.status_code == 429 and allow_429:
        THROTTLED[name] = THROTTLED.get(name, 0) + 1
        resp.success()
    elif resp.status_code >= 400:
        resp.failure(f"{resp.status_code}")
    else:
        resp.success()


class Patient(HttpUser):
    wait_time = between(1, 3)

    def on_start(self) -> None:
        self.account = next(_POOL)
        self.h = {"Authorization": f"Bearer {self.account['access_token']}"}

    def _get(self, path: str, name: str, **params: Any) -> Any:
        with self.client.get(path, headers=self.h, params=params, name=name, catch_response=True) as r:
            _check(r, name)
            return r

    @task(8)
    def monitoring(self) -> None:
        self._get("/api/v1/health/overview", "GET overview")
        self._get(
            "/api/v1/health/trends", "GET trends", metric_type=random.choice(["heart_rate", "steps", "spo2"]), days=30
        )
        self._get("/api/v1/health/measurements", "GET measurements", metric_type="heart_rate", page_size=20)

    @task(6)
    def dashboard(self) -> None:
        self._get("/api/v1/dashboard/summary", "GET dashboard")
        self._get("/api/v1/notifications/unread-count", "GET unread count")
        self._get("/api/v1/notifications", "GET notifications")
        self._get("/api/v1/agents/runs", "GET agent runs")

    @task(2)
    def record_reading(self) -> None:
        body = {
            "metric_type": "heart_rate",
            "value": random.randint(55, 125),
            "measured_at": datetime.now(UTC).replace(microsecond=random.randint(0, 999_999)).isoformat(),
        }
        with self.client.post(
            "/api/v1/health/measurements", headers=self.h, json=body, name="POST measurement", catch_response=True
        ) as r:
            _check(r, "POST measurement") if r.status_code != 409 else r.success()

    @task(2)
    def search(self) -> None:
        with self.client.post(
            "/api/v1/rag/search",
            headers=self.h,
            json={"query": "resting heart rate", "scope": "all"},
            name="POST document search",
            catch_response=True,
        ) as r:
            _check(r, "POST document search", allow_429=True)

    @task(1)
    def agent_no_llm(self) -> None:
        with self.client.post(
            "/api/v1/agents/run",
            headers=self.h,
            json={"request": "How has my heart rate been this week?"},
            name="POST agent run (no LLM)",
            catch_response=True,
        ) as r:
            _check(r, "POST agent run (no LLM)", allow_429=True)
            if r.status_code != 202:
                return
            run_id = r.json()["id"]
        t0 = time.time()
        while time.time() - t0 < 60:
            s = self._get(f"/api/v1/agents/runs/{run_id}/status", "GET agent status")
            if s.status_code == 200 and s.json()["status"] not in ("queued", "running"):
                events.request.fire(
                    request_type="WORKFLOW",
                    name="agent workflow end-to-end (no LLM)",
                    response_time=(time.time() - t0) * 1000,
                    response_length=0,
                    exception=None,
                    context={},
                )
                return
            time.sleep(1)

    @task(1)
    def rag_with_llm(self) -> None:
        with self.client.post(
            "/api/v1/rag/query",
            headers=self.h,
            json={"question": "What resting heart rate was considered typical?", "scope": "all"},
            name="POST document question (LLM)",
            catch_response=True,
            timeout=240,
        ) as r:
            _check(r, "POST document question (LLM)", allow_429=True)

    @task(1)
    def report_with_llm(self) -> None:
        with self.client.post(
            "/api/v1/agents/run",
            headers=self.h,
            json={"request": "Generate my weekly report"},
            name="POST report run (LLM)",
            catch_response=True,
        ) as r:
            _check(r, "POST report run (LLM)", allow_429=True)


@events.quitting.add_listener
def _report(environment: Any, **_kw: Any) -> None:
    out = os.environ.get("THROTTLED_OUT")
    if out:
        with open(out, "w") as f:
            json.dump(THROTTLED, f)
