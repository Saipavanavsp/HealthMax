"""OpenTelemetry tracing (local by default) and the LangSmith guard.

Spans carry identifiers, names, statuses, attempt counts and timings - never prompts, documents, health values or
personal data. Exporters: ``none`` (spans are created but not exported), ``console``, ``otlp`` (to a collector you
run, e.g. on localhost) and ``memory`` (tests). LangChain/LangSmith tracing would send prompts and documents to an
external service, so it is switched off unless ``LANGSMITH_TRACING_APPROVED=true``.
"""

from __future__ import annotations

import os
import threading
from typing import Any

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)
_lock = threading.Lock()
_configured = False
memory_exporter: Any = None  # set when OTEL_EXPORTER=memory

_LANGSMITH_FLAGS = ("LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING", "LANGSMITH_TRACING")


def guard_langsmith() -> bool:
    """Disable LangSmith/LangChain tracing unless explicitly approved. Returns True if it was turned off."""
    if get_settings().langsmith_tracing_approved:
        return False
    disabled = False
    for flag in _LANGSMITH_FLAGS:
        if os.environ.get(flag, "").strip().lower() in ("1", "true", "yes"):
            os.environ[flag] = "false"
            disabled = True
    if disabled:
        log.warning("telemetry.langsmith_disabled", reason="not approved for health data")
    return disabled


def setup() -> None:
    global _configured, memory_exporter
    with _lock:
        if _configured:
            return
        _configured = True
        guard_langsmith()
        s = get_settings()
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter, SimpleSpanProcessor

        provider = TracerProvider(resource=Resource.create({"service.name": s.otel_service_name}))
        if s.otel_exporter == "console":
            provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
        elif s.otel_exporter == "otlp":
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            endpoint = s.otel_exporter_otlp_endpoint or "http://localhost:4318/v1/traces"
            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        elif s.otel_exporter == "memory":
            from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

            memory_exporter = InMemorySpanExporter()
            provider.add_span_processor(SimpleSpanProcessor(memory_exporter))
        trace.set_tracer_provider(provider)
        log.info("telemetry.configured", exporter=s.otel_exporter)


def tracer() -> Any:
    from opentelemetry import trace

    setup()
    return trace.get_tracer("healthmax.agents")
