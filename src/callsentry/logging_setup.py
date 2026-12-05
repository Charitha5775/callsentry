"""Structured JSON logging with request trace correlation and PII redaction."""

import contextvars
import logging
import sys
from pythonjsonlogger.json import JsonFormatter

from callsentry.security.pii_masker import mask_pii

request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")


class TraceAndRedactFilter(logging.Filter):
    """Inject request_id and redact PII/secrets from log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        if isinstance(record.msg, str):
            record.msg = mask_pii(record.msg)
        if record.args and isinstance(record.args, tuple):
            record.args = tuple(mask_pii(a) if isinstance(a, str) else a for a in record.args)
        return True


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger for structured JSON output to stdout."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler(sys.stdout)
    formatter = JsonFormatter(
        "%(asctime)s %(levelname)s %(name)s %(request_id)s %(message)s",
        rename_fields={"asctime": "timestamp", "levelname": "level", "name": "logger"},
    )
    handler.setFormatter(formatter)
    handler.addFilter(TraceAndRedactFilter())
    root.handlers = [handler]
