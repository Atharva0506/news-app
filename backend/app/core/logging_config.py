"""
Structured Logging Configuration

Provides JSON-formatted logging for production (machine-parsable)
and human-readable colored output for development.
"""

import logging
import logging.config
import json
import re
from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import urlparse

from app.core.config import settings

REDACTED = "[REDACTED]"

# Values that are secrets wherever they appear (key formats, tokens, URL credentials).
_SECRET_PATTERNS = [
    (re.compile(r"(?i)\b(api[-_]?key|key|token|access_token|refresh_token|password|secret)=([^&\s\"']+)"), r"\1=" + REDACTED),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*"), "Bearer " + REDACTED),
    (re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"), REDACTED),  # JWT
    (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}"), REDACTED),  # Google API key
    (re.compile(r"\bgsk_[0-9A-Za-z]{20,}"), REDACTED),  # Groq API key
    (re.compile(r"\bre_[0-9A-Za-z_]{16,}"), REDACTED),  # Resend API key
    (re.compile(r"(://[^:/@\s]+:)[^@\s]+@"), r"\1" + REDACTED + "@"),  # user:password@host
]
_EMAIL = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_PUBLIC_RPC_HOSTS = {"api.devnet.solana.com", "api.testnet.solana.com", "api.mainnet-beta.solana.com"}


@lru_cache(maxsize=1)
def _configured_secrets() -> tuple:
    values = [settings.SECRET_KEY, *settings.GOOGLE_API_KEYS, settings.GROQ_API_KEY, settings.RESEND_API_KEY]
    rpc = settings.SOLANA_RPC_URL or ""
    if rpc and urlparse(rpc).hostname not in _PUBLIC_RPC_HOSTS:
        values.append(rpc)  # a provider RPC URL carries its API key
    # Longest first, so a value containing another is removed whole.
    return tuple(sorted({v for v in values if v and len(v) >= 8}, key=len, reverse=True))


def redact(text: str) -> str:
    """Remove secrets and mask e-mail addresses in a log line."""
    for secret in _configured_secrets():
        text = text.replace(secret, REDACTED)
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return _EMAIL.sub(r"\1***@\2", text)


class RedactingFormatter(logging.Formatter):
    """Human-readable lines, with secrets and e-mail addresses removed."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


class JSONFormatter(logging.Formatter):
    """
    Outputs log records as single-line JSON objects.
    Ideal for log aggregation tools (Datadog, Grafana Loki, ELK).
    """

    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }

        # Include exception info if present
        if record.exc_info and record.exc_info[0] is not None:
            log_entry["exception"] = redact(self.formatException(record.exc_info))

        # Include extra fields if attached to the record
        for key in ("user_id", "request_id", "duration_ms", "status_code"):
            value = getattr(record, key, None)
            if value is not None:
                log_entry[key] = value

        return json.dumps(log_entry, default=str)


LOGGING_CONFIG = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {
            "()": JSONFormatter,
        },
        "standard": {
            "()": RedactingFormatter,
            "fmt": "%(asctime)s [%(levelname)-8s] %(name)s:%(funcName)s:%(lineno)d — %(message)s",
            "datefmt": "%Y-%m-%d %H:%M:%S",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "formatter": "standard" if settings.APP_ENV == "development" else "json",
        },
    },
    "root": {
        "level": "INFO",
        "handlers": ["console"],
    },
    "loggers": {
        "app": {
            "level": "DEBUG" if settings.DEBUG else "INFO",
            "handlers": ["console"],
            "propagate": False,
        },
        "uvicorn": {
            "level": "INFO",
            "handlers": ["console"],
            "propagate": False,
        },
        "sqlalchemy.engine": {
            "level": "WARNING",
            "handlers": ["console"],
            "propagate": False,
        },
    },
}


def setup_logging() -> None:
    """Initialize logging configuration. Call once at app startup."""
    logging.config.dictConfig(LOGGING_CONFIG)
