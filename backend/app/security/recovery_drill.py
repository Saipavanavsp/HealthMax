# ruff: noqa: S603, S608  (test tooling: fixed `docker compose` arguments; SQL only interpolates ids validated by uuid.UUID)
"""Failure and recovery drill against the running Docker Compose stack (Phase 7, Stage 8).

    cd backend && python -m app.security.recovery_drill --out app/security/results/recovery.json
    python -m app.security.recovery_drill --only postgres,redis

Runs from the host (needs the ``docker compose`` CLI). One throw-away synthetic account; every scenario restores
the normal configuration before the next one. For each scenario it records what clients saw while the dependency
was down (status codes and error codes, never stack traces), the time until the service was ready again, and
whether work in progress completed without duplicate side effects or an unauthorised release.

Scenarios: postgres, redis, backend (kill during document processing + agent workflow + open live stream),
frontend, llm_down, llm_timeout, models_missing, storage_down, expired_approval.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[3]
RESULTS = Path(__file__).resolve().parent / "results"
PASSWORD = "Recovery-Drill-Pass-123!"
PDF = RESULTS / "recovery-drill.pdf"


def dc(*args: str, env: dict[str, str] | None = None, check: bool = True, files: list[str] | None = None) -> str:
    cmd = ["docker", "compose"]
    for f in files or []:
        cmd += ["-f", f]
    r = subprocess.run(
        [*cmd, *args], cwd=ROOT, capture_output=True, text=True, env={**os.environ, **(env or {})}, timeout=600
    )
    if check and r.returncode != 0:
        raise RuntimeError(f"docker compose {' '.join(args)} failed: {r.stderr[-400:]}")
    return r.stdout


def sql(q: str) -> str:
    user = os.environ.get("POSTGRES_USER", "healthmax")
    return dc("exec", "-T", "db", "psql", "-U", user, "-d", "healthmax", "-tAc", q).strip()


class Drill:
    def __init__(self, api: str, web: str) -> None:
        self.api = httpx.Client(base_url=api, timeout=60)
        self.web = httpx.Client(base_url=web, timeout=60)
        self.h: dict[str, str] = {}
        self.user_id = ""

    # ------------------------------------------------------------------ helpers
    def wait_ready(self, limit: float = 240, path: str = "/readyz") -> float | None:
        t0 = time.time()
        while time.time() - t0 < limit:
            try:
                if self.api.get(path, timeout=3).status_code == 200:
                    return round(time.time() - t0, 1)
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        return None

    def readyz(self) -> tuple[int, Any]:
        try:
            r = self.api.get("/readyz", timeout=5)
            return r.status_code, r.json()
        except (httpx.HTTPError, ValueError) as exc:
            return 0, type(exc).__name__

    def login(self) -> None:
        r = self.api.post("/api/v1/auth/login", json={"email": self.email, "password": PASSWORD})
        r.raise_for_status()
        self.h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    def setup(self) -> None:
        self.email = f"recovery-{uuid.uuid4().hex[:8]}@example.org"
        r = self.api.post(
            "/api/v1/auth/register",
            json={"email": self.email, "password": PASSWORD, "full_name": "Recovery Drill", "role": "patient"},
        )
        r.raise_for_status()
        self.user_id = r.json()["id"]
        self.login()
        self.api.patch("/api/v1/users/me", headers=self.h, json={"patient_profile": {"consent_ai_processing": True}})
        self.api.post("/api/v1/health/simulate", headers=self.h, json={"days": 30, "seed": 7}).raise_for_status()

    def poll(self, client: httpx.Client, path: str, stop: threading.Event, out: list[dict[str, Any]]) -> None:
        """Requests ``path`` every 0.5 s until ``stop``; records what a client sees during the outage."""
        while not stop.is_set():
            t = time.time()
            try:
                r = client.get(path, headers=self.h, timeout=10)
                code = None
                if r.status_code >= 400:
                    try:
                        code = r.json().get("error", {}).get("code") or r.json().get("code")
                    except ValueError:
                        code = "non_json"
                out.append({"t": t, "status": r.status_code, "code": code, "trace": "Traceback" in r.text})
            except httpx.HTTPError as exc:
                out.append({"t": t, "status": 0, "code": type(exc).__name__, "trace": False})
            stop.wait(0.5)

    @staticmethod
    def summarise(samples: list[dict[str, Any]]) -> dict[str, Any]:
        bad = [s for s in samples if s["status"] != 200]
        first_bad = bad[0]["t"] if bad else None
        recovered = next((s["t"] for s in samples if first_bad and s["t"] > first_bad and s["status"] == 200), None)
        counts: dict[str, int] = {}
        for s in samples:
            k = f"{s['status']} {s['code'] or ''}".strip()
            counts[k] = counts.get(k, 0) + 1
        return {
            "requests": len(samples),
            "responses": counts,
            "stack_traces_returned": sum(1 for s in samples if s["trace"]),
            "client_visible_outage_s": round(recovered - first_bad, 1) if first_bad and recovered else 0.0,
        }

    def during(
        self,
        action: Any,
        client: httpx.Client | None = None,
        path: str = "/api/v1/health/overview",
        settle: float = 3.0,
    ) -> dict[str, Any]:
        samples: list[dict[str, Any]] = []
        stop = threading.Event()
        th = threading.Thread(target=self.poll, args=(client or self.api, path, stop, samples), daemon=True)
        th.start()
        time.sleep(1.5)
        t0 = time.time()
        action()
        ready = self.wait_ready()
        time.sleep(settle)
        stop.set()
        th.join()
        return {
            **self.summarise(samples),
            "ready_after_s": round(time.time() - t0 - settle, 1) if ready is not None else None,
        }

    def sse(self, stop: threading.Event, log: dict[str, Any], client: httpx.Client) -> None:
        """A browser-like live stream: reconnects 1 s after a drop (the web app also falls back to polling)."""
        while not stop.is_set():
            try:
                with client.stream(
                    "GET",
                    "/api/v1/stream",
                    headers=self.h,
                    params={"max_seconds": 600},
                    timeout=httpx.Timeout(10, read=None),
                ) as r:
                    if r.status_code != 200:
                        log["refused"].append((time.time(), r.status_code))
                        if r.status_code == 401:
                            self.login()
                        stop.wait(1)
                        continue
                    log["connects"].append(time.time())
                    kind = None
                    for line in r.iter_lines():
                        if stop.is_set():
                            return
                        if line.startswith("event: "):
                            kind = line[7:]
                        elif line.startswith("data: ") and kind == "measurements":
                            log["events"].append(time.time())
            except httpx.HTTPError:
                pass
            if not stop.is_set():
                log["drops"].append(time.time())
                stop.wait(1)

    def record_reading(self) -> float:
        self.readings = getattr(self, "readings", 0) + 1
        t = time.time()
        at = time.gmtime(t - 60 - 7 * self.readings)  # distinct timestamps (duplicates are rejected with 409)
        r = self.api.post(
            "/api/v1/health/measurements",
            headers=self.h,
            json={"metric_type": "steps", "value": 25, "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", at)},
        )
        r.raise_for_status()
        return t

    def start_run(self, task: str = "report") -> dict[str, Any]:
        r = self.api.post("/api/v1/agents/run", headers=self.h, json={"task": task})
        r.raise_for_status()
        return dict(r.json())

    def wait_run(self, run_id: str, limit: float = 300) -> dict[str, Any]:
        t0 = time.time()
        while time.time() - t0 < limit:
            r = self.api.get(f"/api/v1/agents/runs/{run_id}", headers=self.h)
            if r.status_code == 401:
                self.login()
                continue
            run = dict(r.json())
            if run["status"] not in ("queued", "running"):
                return run
            time.sleep(1)
        return dict(self.api.get(f"/api/v1/agents/runs/{run_id}", headers=self.h).json())

    def upload(self) -> httpx.Response:
        return self.api.post(
            "/api/v1/documents/upload",
            headers=self.h,
            files={
                "file": (
                    "recovery-drill.pdf",
                    PDF.read_bytes() + f"\n% {uuid.uuid4().hex}\n".encode(),
                    "application/pdf",
                )
            },
            data={"title": "Recovery drill (synthetic)", "category": "medical_report"},
        )

    def wait_doc(self, doc_id: str, limit: float = 300) -> dict[str, Any]:
        t0 = time.time()
        st: dict[str, Any] = {}
        while time.time() - t0 < limit:
            r = self.api.get(f"/api/v1/documents/{doc_id}/status", headers=self.h)
            if r.status_code == 401:
                self.login()
                continue
            st = dict(r.json())
            if st["status"] in ("completed", "failed"):
                return st
            time.sleep(1)
        return st

    def counts(self, run_id: str) -> dict[str, int]:
        run_id = str(uuid.UUID(run_id))  # validated before it is placed in SQL
        return {
            "reports": int(sql(f"SELECT count(*) FROM agent_reports WHERE run_id = '{run_id}'")),
            "approvals": int(sql(f"SELECT count(*) FROM agent_approvals WHERE run_id = '{run_id}'")),
            "approved_or_recorded": int(
                sql(
                    "SELECT count(*) FROM agent_reports r LEFT JOIN agent_approvals a ON a.run_id = r.run_id "
                    f"WHERE r.run_id = '{run_id}' AND (r.status <> 'draft' OR a.status = 'approved')"
                )
            ),
        }

    def recreate_backend(self, overrides: dict[str, str] | None, ready_path: str = "/readyz") -> float | None:
        files = ["docker-compose.yml"]
        if overrides:
            ov = RESULTS / "recovery-override.yml"
            body = "services:\n  backend:\n    environment:\n" + "".join(
                f'      {k}: "{v}"\n' for k, v in overrides.items()
            )
            ov.write_text(body)
            files.append(str(ov))
        dc("up", "-d", "--no-deps", "--force-recreate", "backend", files=files)
        time.sleep(2)  # the old container may still answer for a moment
        ready = self.wait_ready(path=ready_path)
        if overrides:
            (RESULTS / "recovery-override.yml").unlink(missing_ok=True)
        return ready

    # ------------------------------------------------------------------ scenarios
    def postgres(self) -> dict[str, Any]:
        out = self.during(lambda: dc("restart", "db"))
        out["login_after"] = self.api.post(
            "/api/v1/auth/login", json={"email": self.email, "password": PASSWORD}
        ).status_code
        out["data_intact"] = (
            self.api.get("/api/v1/health/measurements", headers=self.h, params={"metric_type": "heart_rate"})
            .json()
            .get("total", 0)
            > 0
        )
        return out

    def redis(self) -> dict[str, Any]:
        stop = threading.Event()
        log: dict[str, Any] = {"connects": [], "drops": [], "events": [], "refused": []}
        th = threading.Thread(target=self.sse, args=(stop, log, self.api), daemon=True)
        th.start()
        time.sleep(2)
        out = self.during(lambda: dc("restart", "redis"))
        rl = self.api.post("/api/v1/auth/login", json={"email": self.email, "password": PASSWORD}).status_code
        time.sleep(2)
        sent = [self.record_reading() for _ in range(3)]
        time.sleep(3)
        stop.set()
        delivered = sum(1 for s in sent if any(e >= s - 0.05 for e in log["events"]))
        out.update(
            {
                "login_during_or_after": rl,
                "live_stream_connects": len(log["connects"]),
                "live_stream_drops": len(log["drops"]),
                "live_events_after_restart": f"{delivered}/{len(sent)}",
            }
        )
        return out

    def backend(self) -> dict[str, Any]:
        """SIGKILL while a document is being processed, an agent workflow is running and a live stream is open."""
        stop = threading.Event()
        log: dict[str, Any] = {"connects": [], "drops": [], "events": [], "refused": []}
        th = threading.Thread(target=self.sse, args=(stop, log, self.api), daemon=True)
        th.start()
        time.sleep(2)
        up = self.upload()
        up.raise_for_status()
        doc_id = up.json()["id"]
        run = self.start_run("report")
        time.sleep(1.5)
        doc_before = self.api.get(f"/api/v1/documents/{doc_id}/status", headers=self.h).json()
        run_before = self.api.get(f"/api/v1/agents/runs/{run['id']}/status", headers=self.h).json()
        t_kill = time.time()
        dc("kill", "backend")
        time.sleep(2)
        dc("start", "backend")
        ready = self.wait_ready()
        down_s = round(time.time() - t_kill, 1)
        self.login()  # access tokens survive (server-side session), but log in again in case it expired
        done_run = self.wait_run(run["id"])
        doc = self.wait_doc(doc_id)
        trace = self.api.get(f"/api/v1/agents/runs/{run['id']}/trace", headers=self.h).json()
        resumed = [e for e in trace.get("events", []) if e.get("name") == "resume_from_checkpoint"]
        t_reading = self.record_reading()
        time.sleep(3)
        stop.set()
        reconnect = next((c for c in log["connects"] if c > t_kill), None)
        c = self.counts(run["id"])
        # Clean up: decline the draft so the drill never leaves a pending approval behind.
        if done_run.get("status") == "awaiting_approval":
            self.api.post(f"/api/v1/agents/runs/{run['id']}/reject", headers=self.h, json={"note": "drill"})
        return {
            "ready_after_kill_s": ready and down_s,
            "document_at_kill": {k: doc_before.get(k) for k in ("status", "job", "stage", "pages_processed")},
            "document_after": {k: doc.get(k) for k in ("status", "attempts", "pages_processed", "page_count", "error")},
            "workflow_at_kill": run_before.get("status"),
            "workflow_after": done_run.get("status"),
            "workflow_attempts": done_run.get("attempts"),
            "resumed_from_checkpoint": len(resumed),
            "rows_for_run": c,
            "live_stream_reconnected_after_s": round(reconnect - t_kill, 1) if reconnect else None,
            "live_event_after_reconnect": any(e >= t_reading - 0.05 for e in log["events"]),
        }

    def frontend(self) -> dict[str, Any]:
        samples: list[dict[str, Any]] = []
        stop = threading.Event()
        th = threading.Thread(target=self.poll, args=(self.web, "/api/v1/health/overview", stop, samples), daemon=True)
        api_samples: list[dict[str, Any]] = []
        th2 = threading.Thread(
            target=self.poll, args=(self.api, "/api/v1/health/overview", stop, api_samples), daemon=True
        )
        th.start()
        th2.start()
        time.sleep(1.5)
        dc("restart", "frontend")
        t0 = time.time()
        while time.time() - t0 < 120:
            try:
                if self.web.get("/login", timeout=3).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        time.sleep(3)
        stop.set()
        th.join()
        th2.join()
        return {"through_web_proxy": self.summarise(samples), "api_direct_unaffected": self.summarise(api_samples)}

    def llm_down(self) -> dict[str, Any]:
        ready = self.recreate_backend({"LLM_BASE_URL": "http://host.docker.internal:9"})
        return {"ready_s": ready, **self._llm_effects()}

    def llm_timeout(self) -> dict[str, Any]:
        # A non-routable address: connections hang until the client timeout.
        ready = self.recreate_backend({"LLM_BASE_URL": "http://10.255.255.1:11434", "LLM_TIMEOUT_SECONDS": "5"})
        return {"ready_s": ready, **self._llm_effects()}

    def _llm_effects(self) -> dict[str, Any]:
        self.login()
        t = time.time()
        q = self.api.post(
            "/api/v1/rag/query",
            headers=self.h,
            json={"question": "What resting heart rate was considered typical?", "scope": "all"},
        )
        q_ms = round((time.time() - t) * 1000)
        qj = q.json() if q.headers.get("content-type", "").startswith("application/json") else {}
        t = time.time()
        run = self.wait_run(self.start_run("report")["id"])
        run_s = round(time.time() - t, 1)
        result = run.get("result") or {}
        c = self.counts(run["id"])
        if run.get("status") == "awaiting_approval":
            self.api.post(f"/api/v1/agents/runs/{run['id']}/reject", headers=self.h, json={"note": "drill"})
        return {
            "document_question": {
                "status": q.status_code,
                "mode": qj.get("mode"),
                "latency_ms": q_ms,
                "explanation_note": (qj.get("explanation_note") or "")[:160],
            },
            "report_workflow": {
                "status": run.get("status"),
                "seconds": run_s,
                "overview_included": bool(result.get("overview")),
                "sections": [s.get("id") for s in result.get("sections", []) if isinstance(s, dict)],
                "unavailable": result.get("unavailable"),
                "warnings": [str(w)[:120] for w in (result.get("warnings") or [])][:4],
                "rows": c,
            },
            "readyz": self.readyz(),
        }

    def models_missing(self) -> dict[str, Any]:
        ready = self.recreate_backend({"ML_MODEL_DIR": "/nonexistent-models"}, ready_path="/healthz")  # stays degraded
        self.login()
        samples = self.api.get("/api/v1/activity/samples", headers=self.h)
        pred: dict[str, Any] = {
            "samples_status": samples.status_code,
            "body": samples.text[:200],
            "trace": "Traceback" in samples.text,
        }
        if samples.status_code == 200 and samples.json():
            rec = self.api.get(f"/api/v1/activity/samples/{samples.json()[0]['id']}", headers=self.h)
            if rec.status_code == 200:
                body = rec.json()
                p = self.api.post(
                    "/api/v1/activity/predict",
                    headers=self.h,
                    json={
                        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 300)),
                        "sample_rate_hz": body["sample_rate_hz"],
                        "acc_unit": body["acc_unit"],
                        "acc": body["acc"],
                        "gyro": body.get("gyro") or [],
                        "source": "simulated",
                        "store": False,
                    },
                )
                pred = {"status": p.status_code, "body": p.text[:200], "trace": "Traceback" in p.text}
        run = self.wait_run(self.start_run("health_summary")["id"])
        result = run.get("result") or {}
        return {
            "ready_s": ready,
            "readyz": self.readyz(),
            "activity_prediction": pred,
            "health_summary_workflow": {
                "status": run.get("status"),
                "unavailable": result.get("unavailable"),
                "error_code": run.get("error_code"),
            },
        }

    def storage_down(self) -> dict[str, Any]:
        up_ok = self.upload()
        doc_id = up_ok.json().get("id") if up_ok.status_code == 201 else None
        if doc_id:
            self.wait_doc(doc_id)
        dc("stop", "objectstore")
        try:
            t = time.time()
            up = self.upload()
            up_ms = round((time.time() - t) * 1000)
            dl = self.api.get(f"/api/v1/documents/{doc_id}/download", headers=self.h) if doc_id else None
            fetch: int | str | None = None
            if dl is not None and dl.status_code == 200:
                try:
                    fetch = httpx.get(dl.json()["url"], timeout=5).status_code
                except httpx.HTTPError as exc:
                    fetch = type(exc).__name__
            search = self.api.post(
                "/api/v1/rag/search", headers=self.h, json={"query": "resting heart rate", "scope": "all"}
            )
            during = {
                "upload": {
                    "status": up.status_code,
                    "body": up.text[:200],
                    "latency_ms": up_ms,
                    "trace": "Traceback" in up.text,
                },
                "download_link": dl.status_code if dl is not None else None,
                "download_fetch": fetch,
                "search_indexed_text": search.status_code,
                "readyz": self.readyz(),
            }
        finally:
            dc("start", "objectstore")
        time.sleep(5)
        after = self.upload()
        doc2 = after.json().get("id") if after.status_code == 201 else None
        st = self.wait_doc(doc2) if doc2 else {}
        return {
            "during_outage": during,
            "upload_after_restore": after.status_code,
            "processed_after_restore": st.get("status"),
        }

    def expired_approval(self) -> dict[str, Any]:
        run = self.wait_run(self.start_run("report")["id"])
        if run.get("status") != "awaiting_approval":
            return {"skipped": f"run status {run.get('status')}"}
        sql(
            "UPDATE agent_approvals SET expires_at = now() - interval '1 minute' "
            f"WHERE run_id = '{uuid.UUID(run['id'])}'"
        )
        r = self.api.post(
            f"/api/v1/agents/runs/{run['id']}/approve", headers=self.h, json={"data_hash": run["approval"]["data_hash"]}
        )
        after = self.api.get(f"/api/v1/agents/runs/{run['id']}", headers=self.h).json()
        c = self.counts(run["id"])
        if after.get("status") == "awaiting_approval":
            self.api.post(f"/api/v1/agents/runs/{run['id']}/reject", headers=self.h, json={"note": "drill"})
        return {
            "approve_response": {"status": r.status_code, "body": r.text[:200]},
            "run_after": after.get("status"),
            "result_released": after.get("result") is not None and not (after.get("result") or {}).get("draft"),
            "rows": c,
        }

    def cleanup(self) -> None:
        try:
            self.login()
            r = self.api.request(
                "DELETE", "/api/v1/users/me", headers=self.h, json={"password": PASSWORD, "confirm": "DELETE"}
            )
            print(f"cleanup: delete synthetic account -> {r.status_code}")
        except httpx.HTTPError as exc:
            print(f"cleanup failed: {type(exc).__name__}")


SCENARIOS = [
    "postgres",
    "redis",
    "backend",
    "frontend",
    "llm_down",
    "llm_timeout",
    "models_missing",
    "storage_down",
    "expired_approval",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--web", default="http://localhost:3000")
    ap.add_argument("--only", default=",".join(SCENARIOS))
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    d = Drill(a.api, a.web)
    if d.wait_ready(30) is None:
        print("stack not ready")
        return 1
    d.setup()
    results: dict[str, Any] = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    try:
        for name in a.only.split(","):
            print(f"== {name}", flush=True)
            t0 = time.time()
            try:
                results[name] = {**getattr(d, name)(), "scenario_seconds": round(time.time() - t0, 1)}
            except Exception as exc:  # noqa: BLE001 - record and continue with the next scenario
                results[name] = {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}
            print(json.dumps(results[name], indent=2, default=str), flush=True)
            if name in ("llm_down", "llm_timeout", "models_missing"):
                d.recreate_backend(None)  # restore the normal configuration
    finally:
        if any(n in a.only for n in ("llm_down", "llm_timeout", "models_missing")):
            d.recreate_backend(None)
        d.cleanup()
    if a.out:
        Path(a.out).write_text(json.dumps(results, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
