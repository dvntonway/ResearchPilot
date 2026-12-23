"""Structured logging setup with request ID context and secret redaction."""

import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

# Patterns redacted from log messages to prevent accidental secret leakage.
_REDACT_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE),
    re.compile(r"(sk-[A-Za-z0-9_\-]{10,})"),
    re.compile(r"(password[\"']?\s*[:=]\s*[\"']?)[^\"',\s}]+", re.IGNORECASE),
]


def redact_secrets(text: str) -> str:
    """Mask common credential patterns in log output."""
    result = _REDACT_PATTERNS[0].sub(r"\1[REDACTED]", text)
    result = _REDACT_PATTERNS[1].sub("[REDACTED_OPENAI_KEY]", result)
    result = _REDACT_PATTERNS[2].sub(r"\1[REDACTED]", result)
    return result


class RequestIdFilter(logging.Filter):
    """Attach the active request ID to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        return True


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON for production log aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": redact_secrets(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload)


class ConsoleFormatter(logging.Formatter):
    """Human-readable log format for local development with secret redaction."""

    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        return redact_secrets(base)


def configure_logging(log_level: str = "INFO", app_env: str = "development") -> None:
    """Configure root logger based on environment."""
    root = logging.getLogger()
    root.setLevel(log_level.upper())
    root.handlers.clear()

    handler = logging.StreamHandler()
    handler.addFilter(RequestIdFilter())

    if app_env == "production":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            ConsoleFormatter(
                fmt="%(asctime)s | %(levelname)-8s | %(request_id)s | %(name)s | %(message)s"
            )
        )

    root.addHandler(handler)
