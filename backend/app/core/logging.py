"""Structured logging with automatic redaction of sensitive fields."""

from __future__ import annotations

import logging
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


def _redact(_: Any, __: str, event_dict: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    for key in list(event_dict):
        if key.lower() in SENSITIVE_KEYS:
            event_dict[key] = "[REDACTED]"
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


def configure_logging(level: str = "INFO", json: bool = True) -> None:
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
