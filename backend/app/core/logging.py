"""Structured logging with automatic redaction of sensitive fields."""

from __future__ import annotations

import logging
import re
import sys
from collections.abc import MutableMapping
from typing import Any

import structlog

SENSITIVE_KEYS = {
    "password",
    "new_password",
    "current_password",
    "hashed_password",
    "token",
    "access_token",
    "refresh_token",
    "authorization",
    "cookie",
    "set-cookie",
    "secret",
    "jwt_secret_key",
}


# Phase 9: any *_password / *_secret / *_token / *api_key field, and credentials inside connection URLs that end up in
# error messages (e.g. "postgresql://user:pw@host" from a driver error).
_SENSITIVE_SUFFIXES = ("_password", "_secret", "_token", "api_key", "_secret_access_key", "_access_key_id")
_URL_CREDENTIALS = re.compile(r"(?P<scheme>[a-z][a-z0-9+.\-]*://)[^\s:/@]+:[^\s@]+@", re.IGNORECASE)


def _is_sensitive(key: str) -> bool:
    k = key.lower()
    return k in SENSITIVE_KEYS or k.endswith(_SENSITIVE_SUFFIXES)


def _redact(_: Any, __: str, event_dict: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    for key in list(event_dict):
        value = event_dict[key]
        if _is_sensitive(key):
            event_dict[key] = "[REDACTED]"
        elif isinstance(value, str) and "@" in value and "://" in value:
            event_dict[key] = _URL_CREDENTIALS.sub(r"\g<scheme>[REDACTED]@", value)
    return event_dict


def _static_fields(service: str, environment: str) -> Any:
    def add(_: Any, __: str, event_dict: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
        event_dict.setdefault("service", service)
        event_dict.setdefault("environment", environment)
        return event_dict

    return add


def _trace_context(_: Any, __: str, event_dict: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    """The current OpenTelemetry trace id (when a span is active), to join logs with traces."""
    otel = sys.modules.get("opentelemetry.trace")
    if otel is not None and "trace_id" not in event_dict:
        ctx = otel.get_current_span().get_span_context()
        if ctx.is_valid:
            event_dict["trace_id"] = format(ctx.trace_id, "032x")
    return event_dict


# Third-party libraries that log document text, prompts, request bodies or URLs at DEBUG/INFO (Phase 7 finding:
# pdfminer logs raw PDF content at DEBUG). They stay at WARNING whatever LOG_LEVEL is.
QUIET_LIBRARIES = (
    "pdfminer",
    "pdfplumber",
    "pypdfium2",
    "PIL",
    "pytesseract",
    "httpx",
    "httpcore",
    "urllib3",
    "botocore",
    "boto3",
    "s3transfer",
    "openai",
    "anthropic",
    "langchain",
    "langchain_core",
    "langgraph",
    "langsmith",
    "ollama",
    "fastembed",
    "huggingface_hub",
    "multipart",
    "python_multipart",
    "sqlalchemy.engine",
)


def configure_logging(
    level: str = "INFO", json: bool = True, service: str = "healthmax-api", environment: str = "development"
) -> None:
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level.upper(), force=True)
    # Uvicorn's own access log would duplicate our request log (and include query strings).
    logging.getLogger("uvicorn.access").disabled = True
    for name in QUIET_LIBRARIES:
        logging.getLogger(name).setLevel(logging.WARNING)

    renderer: Any = structlog.processors.JSONRenderer() if json else structlog.dev.ConsoleRenderer()
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _static_fields(service, environment),
            _trace_context,
            _redact,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level.upper())),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> Any:
    return structlog.get_logger(name)
