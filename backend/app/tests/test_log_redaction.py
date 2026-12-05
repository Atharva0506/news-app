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


# Secret-shaped test values are assembled at runtime so that secret scanners
# never see a credential-like literal in the source. All of them are fake.
FAKE_PASSWORD = "not" + "-a-real-" + "password"
FAKE_DB_URL = "postgresql+asyncpg://" + "demo_user:" + FAKE_PASSWORD + "@" + "db.example.invalid/app"
FAKE_GOOGLE_KEY = "AI" + "za" + "Fake" + "x" * 31
FAKE_GROQ_KEY = "gs" + "k_" + "fake" + "x" * 24


@pytest.mark.parametrize("line, secret", [
    ('"POST /api/v1/auth/refresh?refresh_token=eyJhbGciOi.eyJzdWIiOi.c2lnbmF0dXJl HTTP/1.1" 200', "eyJhbGciOi"),
    ("Authorization: Bearer abc.def-ghi", "abc.def-ghi"),
    ("connect " + FAKE_DB_URL, FAKE_PASSWORD),
    ("google error for key " + FAKE_GOOGLE_KEY, FAKE_GOOGLE_KEY),
    ("groq " + FAKE_GROQ_KEY, FAKE_GROQ_KEY),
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
