"""Structured JSON logging configuration using structlog."""

import logging
import re
import sys
from typing import Any, TextIO, cast

import structlog

_SECRET_QUERY_RE = re.compile(r"([?&](?:key|api_key|token)=)[^&\s'\"]+", re.IGNORECASE)


def redact_secrets(text: str) -> str:
    """Redact sensitive query parameter values such as ?key=... or &api_key=... from text."""
    return _SECRET_QUERY_RE.sub(r"\1REDACTED", text)


def format_exception_for_log(exc: BaseException) -> str:
    """Format an exception with its class name and redacted message (never blank)."""
    msg = redact_secrets(str(exc).strip())
    return f"{type(exc).__name__}: {msg}" if msg else type(exc).__name__


class _DynamicStdout:
    """Delegate writes to the current sys.stdout so pytest capsys never hits a closed stream."""

    def write(self, message: str) -> int:
        return sys.stdout.write(message)

    def flush(self) -> None:
        sys.stdout.flush()


def configure_logging(log_level: str = "INFO") -> None:
    """Configure structlog to emit structured JSON logs with ISO timestamps."""
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=numeric_level,
        force=True,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True, key="timestamp"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer(),
    ]

    structlog.configure(
        processors=shared_processors,
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(file=cast(TextIO, _DynamicStdout())),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str | None = None, **initial_values: Any) -> structlog.stdlib.BoundLogger:
    """Return a bound structlog logger instance."""
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name, **initial_values)
    return logger


def bind_request_id(request_id: str) -> None:
    """Bind a correlation request_id into the async/thread-local context."""
    structlog.contextvars.bind_contextvars(request_id=request_id)


def clear_request_context() -> None:
    """Clear bound context variables after request completion."""
    structlog.contextvars.clear_contextvars()
