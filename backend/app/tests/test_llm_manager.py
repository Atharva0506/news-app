"""Timeout, retry, budget and fallback policy of the LLM manager, with fake providers."""
import asyncio
import json
import time

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.output_parsers import JsonOutputParser, StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

from app.core.config import settings
from app.services.ai_agents.llm_manager import (
    LLMProviderManager,
    LLMUnavailableError,
    Provider,
    classify_error,
    llm_manager,
    llm_request,
)

PROMPT = ChatPromptTemplate.from_template("Say something about {topic}")


class FakeLLM:
    """Duck-typed chat model. mode: ok | hang | rate_limit | error | break_mid_stream."""

    def __init__(self, mode="ok", text="hello", usage=(7, 3)):
        self.mode, self.text, self.usage = mode, text, usage
        self.calls = 0

    def _usage(self):
        return {"input_tokens": self.usage[0], "output_tokens": self.usage[1],
                "total_tokens": sum(self.usage)}

    async def _fail_or_wait(self):
        if self.mode == "hang":
            await asyncio.sleep(3600)
        if self.mode == "rate_limit":
            raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")
        if self.mode == "error":
            raise RuntimeError("503 Service Unavailable")

    async def ainvoke(self, messages):
        self.calls += 1
        await self._fail_or_wait()
        return AIMessage(content=self.text, usage_metadata=self._usage())

    async def astream(self, messages):
        self.calls += 1
        await self._fail_or_wait()
        yield AIMessageChunk(content=self.text[:2])
        if self.mode == "break_mid_stream":
            raise RuntimeError("connection reset")
        yield AIMessageChunk(content=self.text[2:], usage_metadata=self._usage())


@pytest.fixture
def fast_policy(monkeypatch):
    monkeypatch.setattr(settings, "LLM_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(settings, "LLM_MAX_ATTEMPTS", 2)
    monkeypatch.setattr(settings, "LLM_REQUEST_BUDGET_SECONDS", 5.0)
    monkeypatch.setattr(settings, "LLM_RATE_LIMIT_COOLDOWN_SECONDS", 60.0)


def use(monkeypatch, *providers):
    monkeypatch.setattr(llm_manager, "providers", list(providers))
    monkeypatch.setattr(llm_manager, "_next_primary", 0)


async def test_timeout_on_gemini_falls_back_to_groq(monkeypatch, fast_policy):
    gemini, groq = FakeLLM("hang"), FakeLLM("ok", text="from groq", usage=(11, 4))
    use(monkeypatch, Provider("gemini", "g-model", gemini), Provider("groq", "q-model", groq))

    started = time.monotonic()
    with llm_request() as req:
        out = await llm_manager.invoke(PROMPT, StrOutputParser(), {"topic": "x"}, node="summarizer")

    assert out == "from groq"
    assert time.monotonic() - started < 1.0  # cut off at the 0.2s attempt timeout
    [call] = req.calls
    assert (call.node, call.provider, call.model) == ("summarizer", "groq", "q-model")
    assert call.fallback_used and call.fallback_reason == "timeout"
    assert call.attempts == 2 and call.error is None
    assert (call.input_tokens, call.output_tokens) == (11, 4)


async def test_success_on_primary_is_not_a_fallback(monkeypatch, fast_policy):
    use(monkeypatch, Provider("gemini", "g", FakeLLM(text='{"a": 1}')), Provider("groq", "q", FakeLLM()))
    with llm_request() as req:
        out = await llm_manager.invoke(PROMPT, JsonOutputParser(), {"topic": "x"}, node="classifier")
    assert out == {"a": 1}
    assert req.calls[0].provider == "gemini"
    assert not req.calls[0].fallback_used and req.calls[0].fallback_reason is None


async def test_rate_limit_cools_gemini_down_instead_of_switching_for_the_day(monkeypatch, fast_policy):
    gemini, groq = FakeLLM("rate_limit"), FakeLLM(text="ok")
    use(monkeypatch, Provider("gemini", "g", gemini), Provider("groq", "q", groq))

    await llm_manager.invoke(PROMPT, StrOutputParser(), {"topic": "x"}, node="n")
    await llm_manager.invoke(PROMPT, StrOutputParser(), {"topic": "x"}, node="n")
    assert gemini.calls == 1  # skipped while cooling down
    assert groq.calls == 2

    # Once the cooldown has passed Gemini is the first choice again.
    gemini.mode = "ok"
    llm_manager.providers[0].cooldown_until = time.monotonic() - 1
    with llm_request() as req:
        await llm_manager.invoke(PROMPT, StrOutputParser(), {"topic": "x"}, node="n")
    assert req.calls[0].provider == "gemini"


async def test_all_providers_failing_raises_a_safe_code(monkeypatch, fast_policy):
    use(monkeypatch, Provider("gemini", "g", FakeLLM("error")), Provider("groq", "q", FakeLLM("hang")))
    with llm_request() as req:
        with pytest.raises(LLMUnavailableError) as exc:
            await llm_manager.invoke(PROMPT, StrOutputParser(), {"topic": "x"}, node="n")
    assert exc.value.code == "timeout"  # the last attempt's reason
    assert req.calls[0].error == "timeout" and req.calls[0].fallback_reason == "provider_error"


async def test_no_providers_configured(monkeypatch, fast_policy):
    use(monkeypatch)
    with pytest.raises(LLMUnavailableError) as exc:
        await llm_manager.invoke(PROMPT, StrOutputParser(), {"topic": "x"}, node="n")
    assert exc.value.code == "no_provider"


async def test_max_attempts_limits_fallback(monkeypatch, fast_policy):
    monkeypatch.setattr(settings, "LLM_MAX_ATTEMPTS", 1)
    groq = FakeLLM()
    use(monkeypatch, Provider("gemini", "g", FakeLLM("error")), Provider("groq", "q", groq))
    with pytest.raises(LLMUnavailableError):
        await llm_manager.invoke(PROMPT, StrOutputParser(), {"topic": "x"}, node="n")
    assert groq.calls == 0


async def test_request_budget_bounds_every_call_in_the_request(monkeypatch, fast_policy):
    monkeypatch.setattr(settings, "LLM_TIMEOUT_SECONDS", 10.0)
    use(monkeypatch, Provider("gemini", "g", FakeLLM("hang")), Provider("groq", "q", FakeLLM("hang")))

    started = time.monotonic()
    with llm_request(budget_seconds=0.3) as req:
        for _ in range(3):
            with pytest.raises(LLMUnavailableError):
                await llm_manager.invoke(PROMPT, StrOutputParser(), {"topic": "x"}, node="n")
    assert time.monotonic() - started < 1.0
    assert req.calls[-1].error == "budget_exhausted"


async def test_stream_falls_back_before_first_chunk(monkeypatch, fast_policy):
    use(monkeypatch, Provider("gemini", "g", FakeLLM("hang")), Provider("groq", "q", FakeLLM(text="streamed")))
    with llm_request() as req:
        chunks = [c async for c in llm_manager.stream_text(PROMPT, {"topic": "x"}, node="ask")]
    assert "".join(chunks) == "streamed"
    assert req.calls[0].provider == "groq" and req.calls[0].fallback_reason == "timeout"
    assert req.calls[0].output_tokens == 3


async def test_stream_does_not_restart_after_partial_output(monkeypatch, fast_policy):
    groq = FakeLLM(text="other")
    use(monkeypatch, Provider("gemini", "g", FakeLLM("break_mid_stream", text="partial")), Provider("groq", "q", groq))
    received = []
    with llm_request() as req:
        with pytest.raises(LLMUnavailableError):
            async for c in llm_manager.stream_text(PROMPT, {"topic": "x"}, node="ask"):
                received.append(c)
    assert received == ["pa"]
    assert groq.calls == 0
    assert req.calls[0].error == "provider_error"


def test_sdk_clients_use_the_policy_timeout_and_no_hidden_retries(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_API_KEY", "fake-gemini-key")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "fake-groq-key")
    manager = LLMProviderManager()
    assert [p.name for p in manager.providers] == ["gemini", "groq"]
    gemini, groq = manager.providers[0].llm, manager.providers[1].llm
    assert gemini.max_retries == 0 and gemini.timeout == settings.LLM_TIMEOUT_SECONDS
    assert groq.max_retries == 0 and groq.request_timeout == settings.LLM_TIMEOUT_SECONDS


def test_logs_never_include_api_keys(monkeypatch, caplog):
    monkeypatch.setattr(settings, "GOOGLE_API_KEY", "AIzaSECRETKEYVALUE12345")
    caplog.set_level("DEBUG")
    LLMProviderManager()
    assert "AIzaSECRETKEYVALUE12345" not in caplog.text
    assert "12345" not in caplog.text


@pytest.mark.parametrize("exc, code", [
    (asyncio.TimeoutError(), "timeout"),
    (RuntimeError("429 Too Many Requests"), "rate_limited"),
    (RuntimeError("ResourceExhausted: quota"), "rate_limited"),
    (RuntimeError("503 UNAVAILABLE"), "provider_error"),
    (ValueError("something odd"), "error"),
])
def test_classify_error(exc, code):
    assert classify_error(exc) == code


async def test_pipeline_completes_through_groq_when_gemini_hangs(monkeypatch, fast_policy):
    from app.services.ai_agents.graph import news_graph

    answer = json.dumps({
        "quality_score": 0.9, "category": "Technology", "sentiment": "Neutral", "tags": ["a"],
        "summary_short": "short", "summary_detail": "detail",
        "bias_score": 0.1, "bias_explanation": "balanced",
    })
    use(monkeypatch, Provider("gemini", "g", FakeLLM("hang")), Provider("groq", "q", FakeLLM(text=answer)))

    state = {"article_id": "a1", "title": "T", "content": "C", "is_premium": True, "quality_score": 1.0}
    with llm_request() as req:
        final = await news_graph.ainvoke(state)

    assert final["summary_short"] == "short" and final["bias_explanation"] == "balanced"
    assert [c.node for c in req.calls] == ["collector", "classifier", "summarizer", "bias"]
    assert all(c.provider == "groq" and c.fallback_used for c in req.calls)
