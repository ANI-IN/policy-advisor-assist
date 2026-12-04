"""JSON-lines logging with a request id on every record.

The request id lives in a context variable set by the API middleware, so any logger in any
module picks it up without passing it around. Logs go to stderr: stdout stays free for
programs, such as an MCP stdio server, that use it as a protocol channel.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Iterable
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import IO, Any

_HANDLER_NAME = "policy_advisor.json"

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

_RESERVED = set(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    """One JSON object per line: time, level, logger, message, request_id and extras."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None) or request_id_var.get(),
        }
        for key, value in record.__dict__.items():
            if key not in _RESERVED and key not in payload and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(
    level: str = "INFO",
    filters: Iterable[logging.Filter] = (),
    stream: IO[str] | None = None,
) -> logging.Handler:
    """Install one JSON handler on the root logger, replacing the one installed earlier.

    ``filters`` are attached to the root logger and to the handler. The handler is the one
    that matters: a filter on a logger only sees records logged on that logger, while a
    handler filter sees records propagated from every logger.
    """
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(JsonFormatter())
    handler.set_name(_HANDLER_NAME)
    root = logging.getLogger()
    for existing in list(root.handlers):
        if existing.get_name() == _HANDLER_NAME:
            root.removeHandler(existing)
    for existing_filter in list(root.filters):
        root.removeFilter(existing_filter)
    for log_filter in filters:
        handler.addFilter(log_filter)
        root.addFilter(log_filter)
    root.addHandler(handler)
    root.setLevel(level.upper())
    return handler
