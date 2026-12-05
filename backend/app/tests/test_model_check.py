"""The live model check and the error code for a retired model."""
from pathlib import Path

from app.core.config import Settings
from app.services.ai_agents.llm_manager import Provider, classify_error
from app.services.ai_agents.model_check import check_providers
from app.tests.fakes import FakeLLM


class RetiredModel:
    """What langchain-groq raises for a model Groq has removed."""

    async def ainvoke(self, messages):
        raise RuntimeError(
            "Error code: 404 - {'error': {'message': 'The model `old-model` does not exist', "
            "'type': 'invalid_request_error', 'code': 'model_not_found'}}"
        )


def test_retired_model_has_its_own_error_code():
    assert classify_error(RuntimeError("404 model_not_found")) == "model_unavailable"
    assert classify_error(RuntimeError("The model x has been decommissioned")) == "model_unavailable"


async def test_check_reports_each_provider_without_messages():
    results = await check_providers([
        Provider("gemini", "g-model", FakeLLM(text="OK")),
        Provider("groq", "old-model", RetiredModel()),
    ])
    assert [(r["provider"], r["ok"], r["error"]) for r in results] == [
        ("gemini", True, None),
        ("groq", False, "model_unavailable"),
    ]
    assert "does not exist" not in str(results)


async def test_check_times_out_a_hanging_provider():
    [r] = await check_providers([Provider("gemini", "g", FakeLLM("hang"))], timeout=0.1)
    assert r["error"] == "timeout"


def test_default_groq_model_is_the_documented_one():
    # llama-3.1-8b-instant was retired by Groq and returned 404 on every fallback.
    default = Settings.model_fields["GROQ_MODEL"].default
    assert default == "openai/gpt-oss-20b"
    env_example = Path(__file__).resolve().parents[2] / ".env.example"
    assert f"GROQ_MODEL={default}" in env_example.read_text()
