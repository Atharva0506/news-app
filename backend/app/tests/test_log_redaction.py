"""Secrets and e-mail addresses never reach the log output."""
import io
import json
import logging

import pytest

from app.core import logging_config
from app.core.config import settings
from app.core.logging_config import JSONFormatter, RedactingFormatter, redact


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "groq-secret-value-123")
    monkeypatch.setattr(settings, "SOLANA_RPC_URL", "https://mainnet.helius-rpc.com/?api-key=rpc-secret-456")
    logging_config._configured_secrets.cache_clear()
    yield
    logging_config._configured_secrets.cache_clear()


@pytest.mark.parametrize("line, secret", [
    ('"POST /api/v1/auth/refresh?refresh_token=eyJhbGciOi.eyJzdWIiOi.c2lnbmF0dXJl HTTP/1.1" 200', "eyJhbGciOi"),
    ("Authorization: Bearer abc.def-ghi", "abc.def-ghi"),
    ("connect postgresql+asyncpg://neon_user:s3cr3tPass@ep-x.neon.tech/db", "s3cr3tPass"),
    ("google error for key AIzaSyA1234567890abcdefghijklmnop", "AIzaSyA1234567890"),
    ("groq gsk_abcdefghijklmnopqrstuvwxyz123", "gsk_abcdefghij"),
    ("GET /v1/models?key=plainkey123", "plainkey123"),
])
def test_known_secret_shapes_are_removed(line, secret):
    out = redact(line)
    assert secret not in out and "[REDACTED]" in out


def test_configured_secret_values_are_removed(configured):
    out = redact("calling groq with groq-secret-value-123 via https://mainnet.helius-rpc.com/?api-key=rpc-secret-456")
    assert "groq-secret-value-123" not in out and "rpc-secret-456" not in out


def test_email_addresses_are_masked():
    assert redact("Failed to send email to jane.doe@example.com") == "Failed to send email to j***@example.com"


def _emit(formatter, exc_text):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(formatter)
    log = logging.getLogger("test.redaction")
    log.addHandler(handler)
    log.propagate = False
    try:
        raise RuntimeError(exc_text)
    except RuntimeError:
        log.exception("failed for user bob@example.com")
    finally:
        log.removeHandler(handler)
    return stream.getvalue()


@pytest.mark.parametrize("formatter", [RedactingFormatter("%(message)s"), JSONFormatter()])
def test_formatters_redact_messages_and_tracebacks(configured, formatter):
    out = _emit(formatter, "upstream said groq-secret-value-123 is invalid")
    assert "groq-secret-value-123" not in out
    assert "bob@example.com" not in out
    if isinstance(formatter, JSONFormatter):
        assert "[REDACTED]" in json.loads(out)["exception"]
