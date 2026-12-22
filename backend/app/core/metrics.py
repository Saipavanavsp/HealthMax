"""Operational metrics in the Prometheus text format (Phase 9), without an extra dependency.

Labels are low-cardinality operational values only: route TEMPLATES (``/api/v1/documents/{document_id}``, never the
id), HTTP status, component names, model names and outcomes. Never user ids, emails, health values, document
text, prompts or secrets. Served at ``GET /metrics`` (bearer METRICS_TOKEN; see main.py), scraped by Prometheus.

The registry is per process. The API runs as one uvicorn worker (docs/phase9-production-architecture.md); with
several workers each would expose its own counters.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

_LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)
_SLOW_BUCKETS = (0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0)


def _escape(v: str) -> str:
    return v.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _labels(names: Sequence[str], values: Sequence[str], extra: str = "") -> str:
    parts = [f'{n}="{_escape(str(v))}"' for n, v in zip(names, values, strict=True)]
    if extra:
        parts.append(extra)
    return "{" + ",".join(parts) + "}" if parts else ""


def _num(v: float) -> str:
    if math.isinf(v):
        return "+Inf"
    return repr(float(v)) if not float(v).is_integer() else str(int(v))


class _Metric:
    kind = ""

    def __init__(self, name: str, help_: str, labels: Sequence[str] = ()) -> None:
        self.name, self.help, self.label_names = name, help_, tuple(labels)
        self._lock = threading.Lock()

    def _key(self, labels: dict[str, str]) -> tuple[str, ...]:
        return tuple(str(labels.get(n, "")) for n in self.label_names)

    def header(self) -> list[str]:
        return [f"# HELP {self.name} {self.help}", f"# TYPE {self.name} {self.kind}"]

    def render(self) -> list[str]:
        raise NotImplementedError


class Counter(_Metric):
    kind = "counter"

    def __init__(self, *a: Any, **kw: Any) -> None:
        super().__init__(*a, **kw)
        self._values: dict[tuple[str, ...], float] = {}

    def inc(self, amount: float = 1.0, **labels: str) -> None:
        k = self._key(labels)
        with self._lock:
            self._values[k] = self._values.get(k, 0.0) + amount

    def value(self, **labels: str) -> float:
        return self._values.get(self._key(labels), 0.0)

    def render(self) -> list[str]:
        with self._lock:
            items = sorted(self._values.items())
        return self.header() + [f"{self.name}{_labels(self.label_names, k)} {_num(v)}" for k, v in items]


class Histogram(_Metric):
    kind = "histogram"

    def __init__(self, *a: Any, buckets: Sequence[float] = _LATENCY_BUCKETS, **kw: Any) -> None:
        super().__init__(*a, **kw)
        self.buckets = (*sorted(buckets), math.inf)
        self._data: dict[tuple[str, ...], list[float]] = {}  # bucket counts..., sum, count

    def observe(self, seconds: float, **labels: str) -> None:
        k = self._key(labels)
        with self._lock:
            row = self._data.setdefault(k, [0.0] * (len(self.buckets) + 2))
            for i, b in enumerate(self.buckets):
                if seconds <= b:
                    row[i] += 1
            row[-2] += seconds
            row[-1] += 1

    @contextmanager
    def time(self, **labels: str) -> Iterator[dict[str, str]]:
        """Times the block; the yielded dict can change labels (e.g. outcome) before it ends."""
        start, lab = time.perf_counter(), dict(labels)
        try:
            yield lab
        finally:
            self.observe(time.perf_counter() - start, **lab)

    def count(self, **labels: str) -> float:
        row = self._data.get(self._key(labels))
        return row[-1] if row else 0.0

    def render(self) -> list[str]:
        out = self.header()
        with self._lock:
            items = sorted((k, list(v)) for k, v in self._data.items())
        for k, row in items:
            for i, b in enumerate(self.buckets):
                le = 'le="' + _num(b) + '"'
                out.append(f"{self.name}_bucket{_labels(self.label_names, k, le)} {_num(row[i])}")
            out.append(f"{self.name}_sum{_labels(self.label_names, k)} {_num(row[-2])}")
            out.append(f"{self.name}_count{_labels(self.label_names, k)} {_num(row[-1])}")
        return out


class Gauge(_Metric):
    """Computed at scrape time by a callback returning {label values tuple: value}."""

    kind = "gauge"

    def __init__(self, *a: Any, fn: Callable[[], dict[tuple[str, ...], float]], **kw: Any) -> None:
        super().__init__(*a, **kw)
        self.fn = fn

    def render(self) -> list[str]:
        try:
            values = self.fn()
        except Exception:  # noqa: BLE001 - one failing collector must not break the scrape
            return self.header()
        return self.header() + [
            f"{self.name}{_labels(self.label_names, k)} {_num(v)}" for k, v in sorted(values.items())
        ]


_registry: list[_Metric] = []


def _reg(m: Any) -> Any:
    _registry.append(m)
    return m


# ------------------------------------------------------------------ HTTP
http_requests = _reg(Counter("healthmax_http_requests_total", "HTTP requests.", ("method", "route", "status")))
http_duration = _reg(Histogram("healthmax_http_request_duration_seconds", "HTTP request latency.", ("method", "route")))
http_errors = _reg(Counter("healthmax_http_errors_total", "HTTP error responses by category.", ("category",)))

# ------------------------------------------------------------------ dependencies / background work
dependency_errors = _reg(
    Counter("healthmax_dependency_errors_total", "Failed calls to a dependency.", ("dependency", "error_type"))
)
background_jobs = _reg(Counter("healthmax_background_jobs_total", "Finished background jobs.", ("kind", "outcome")))
background_duration = _reg(
    Histogram("healthmax_background_job_duration_seconds", "Background job duration.", ("kind",), buckets=_SLOW_BUCKETS)
)

# ------------------------------------------------------------------ AI / ML
ai_inference_duration = _reg(
    Histogram("healthmax_ml_inference_duration_seconds", "ML model inference latency.", ("model", "outcome"))
)
model_loads = _reg(Counter("healthmax_ml_model_loads_total", "ML model load attempts.", ("model", "outcome")))
rag_retrieval_duration = _reg(
    Histogram("healthmax_rag_retrieval_duration_seconds", "Document retrieval latency.", ("mode",))
)
llm_duration = _reg(
    Histogram(
        "healthmax_llm_call_duration_seconds",
        "Language model call latency.",
        ("component", "outcome"),
        buckets=_SLOW_BUCKETS,
    )
)
llm_failures = _reg(Counter("healthmax_llm_failures_total", "Language model failures.", ("component", "reason")))
agent_runs = _reg(Counter("healthmax_agent_runs_total", "Finished agent workflows.", ("status",)))
agent_duration = _reg(
    Histogram("healthmax_agent_run_duration_seconds", "Agent workflow duration.", ("status",), buckets=_SLOW_BUCKETS)
)
circuit_open = _reg(Counter("healthmax_circuit_open_total", "Circuit breaker openings.", ("component",)))

_started = time.time()


def register_gauge(
    name: str, help_: str, labels: Sequence[str], fn: Callable[[], dict[tuple[str, ...], float]]
) -> None:
    if not any(m.name == name for m in _registry):
        _registry.append(Gauge(name, help_, labels, fn=fn))


def error_category(status: int) -> str | None:
    """A coarse, non-identifying category for logs and metrics."""
    if status < 400:
        return None
    return {
        401: "auth",
        403: "auth",
        404: "not_found",
        409: "conflict",
        413: "too_large",
        422: "validation",
        429: "rate_limited",
        503: "dependency_unavailable",
        504: "timeout",
    }.get(status, "server_error" if status >= 500 else "client_error")


def render() -> str:
    lines = [
        "# HELP healthmax_process_start_time_seconds Process start time.",
        "# TYPE healthmax_process_start_time_seconds gauge",
        f"healthmax_process_start_time_seconds {_started:.0f}",
    ]
    for m in list(_registry):
        lines.extend(m.render())
    return "\n".join(lines) + "\n"


def reset() -> None:
    """Tests only."""
    for m in _registry:
        if isinstance(m, Counter):
            m._values.clear()
        elif isinstance(m, Histogram):
            m._data.clear()
