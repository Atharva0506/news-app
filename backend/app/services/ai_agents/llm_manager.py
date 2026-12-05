"""LLM calls with one timeout/retry policy, a per-request time budget and a fallback.

Every call goes through ``LLMProviderManager.invoke`` or ``.stream_text``:

* Candidates are tried in order: the Gemini keys (rotating), then Groq.
  Any failure (timeout, 429, 5xx, connection error, unparsable output) moves on
  to the next candidate, up to ``LLM_MAX_ATTEMPTS``.
* Each attempt is cut off after ``LLM_TIMEOUT_SECONDS`` or when the request's
  budget runs out, whichever is first. The SDKs' own retries are disabled so
  they cannot outlast the budget.
* A provider that answers 429 is skipped for ``LLM_RATE_LIMIT_COOLDOWN_SECONDS``.
* A stream only falls back before its first chunk: after that the user has
  already seen part of an answer, so a failure is raised instead.

``llm_request()`` opens the budget for one HTTP request and collects an
``LLMCall`` record per call (provider, model, latency, tokens, fallback, error
code). Records never contain prompts, outputs or keys.
"""
import asyncio
import contextlib
import contextvars
import logging
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Dict, List, Optional

from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import settings

logger = logging.getLogger("app.services.ai_agents.llm_manager")


class LLMUnavailableError(Exception):
    """No provider produced an answer. ``code`` is safe to show and log."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass
class LLMCall:
    node: str
    provider: Optional[str] = None
    model: Optional[str] = None
    latency_ms: int = 0
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    attempts: int = 0
    fallback_used: bool = False
    fallback_reason: Optional[str] = None  # error code of the first failed attempt
    error: Optional[str] = None  # set when the call failed in the end


@dataclass
class LLMRequest:
    deadline: float
    calls: List[LLMCall] = field(default_factory=list)

    def remaining(self) -> float:
        return self.deadline - time.monotonic()

    def output_tokens(self) -> int:
        return sum(c.output_tokens or 0 for c in self.calls)


_current_request: contextvars.ContextVar[Optional[LLMRequest]] = contextvars.ContextVar(
    "llm_request", default=None
)


@contextlib.contextmanager
def llm_request(budget_seconds: Optional[float] = None):
    """Give every LLM call inside this block one shared deadline and call log."""
    budget = settings.LLM_REQUEST_BUDGET_SECONDS if budget_seconds is None else budget_seconds
    request = LLMRequest(deadline=time.monotonic() + budget)
    token = _current_request.set(request)
    try:
        yield request
    finally:
        # A streaming generator may be closed from another context (client gone).
        with contextlib.suppress(ValueError):
            _current_request.reset(token)


@dataclass
class Provider:
    name: str  # "gemini" or "groq"
    model: str
    llm: Any  # BaseChatModel, or a test double with ainvoke/astream
    cooldown_until: float = 0.0


def classify_error(exc: BaseException) -> str:
    """Map a provider exception to a short code. Never returns the message."""
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return "timeout"
    if isinstance(exc, LLMUnavailableError):
        return exc.code
    text = f"{type(exc).__name__} {exc}".lower()
    if "429" in text or "resourceexhausted" in text or "resource_exhausted" in text or "quota" in text or "rate limit" in text or "ratelimit" in text:
        return "rate_limited"
    if "timeout" in text or "timed out" in text or "deadline" in text:
        return "timeout"
    if "outputparser" in text or "jsondecode" in text or "invalid json" in text:
        return "bad_output"
    if "model_not_found" in text or "decommissioned" in text or ("404" in text and "model" in text):
        return "model_unavailable"  # the provider retired or renamed the model
    if "safety" in text or "recitation" in text or "blocked" in text:
        return "safety_block"
    if any(s in text for s in ("500", "502", "503", "504", "unavailable", "internal", "overloaded", "connect")):
        return "provider_error"
    return "error"


def _text_of(chunk: Any) -> str:
    # langchain-core 1.x: .text is a str subclass that flattens list content.
    return str(getattr(chunk, "text", "") or "")


def _usage(message: Any) -> tuple[Optional[int], Optional[int]]:
    usage = getattr(message, "usage_metadata", None) or {}
    return usage.get("input_tokens"), usage.get("output_tokens")


class LLMProviderManager:
    def __init__(self):
        self.providers: List[Provider] = []
        self._next_primary = 0
        self._initialize_providers()

    def _initialize_providers(self) -> None:
        from langchain_google_genai import ChatGoogleGenerativeAI
        from langchain_groq import ChatGroq

        for i, key in enumerate(settings.GOOGLE_API_KEYS):
            try:
                llm: BaseChatModel = ChatGoogleGenerativeAI(
                    model=settings.GEMINI_MODEL,
                    google_api_key=key,
                    temperature=0.3,
                    timeout=settings.LLM_TIMEOUT_SECONDS,
                    max_retries=0,
                )
                self.providers.append(Provider("gemini", settings.GEMINI_MODEL, llm))
            except Exception as e:
                logger.warning("Could not set up Gemini key #%d: %s", i + 1, type(e).__name__)

        if settings.GROQ_API_KEY:
            try:
                groq = ChatGroq(
                    model=settings.GROQ_MODEL,
                    api_key=settings.GROQ_API_KEY,
                    temperature=0.3,
                    timeout=settings.LLM_TIMEOUT_SECONDS,
                    max_retries=0,
                )
                self.providers.append(Provider("groq", settings.GROQ_MODEL, groq))
            except Exception as e:
                logger.warning("Could not set up Groq: %s", type(e).__name__)

        if not self.providers:
            logger.critical("No LLM provider could be set up")

    # ── selection ──────────────────────────────────────────────────────────

    def _candidates(self) -> List[Provider]:
        """Providers to try, in order: Gemini keys from the rotation point, then the rest."""
        now = time.monotonic()
        primary = [p for p in self.providers if p.name == "gemini"]
        if primary:
            start = self._next_primary % len(primary)
            primary = primary[start:] + primary[:start]
        others = [p for p in self.providers if p.name != "gemini"]
        ready = [p for p in primary + others if p.cooldown_until <= now]
        return ready[: max(1, settings.LLM_MAX_ATTEMPTS)]

    def _on_failure(self, provider: Provider, code: str) -> None:
        if code == "rate_limited":
            provider.cooldown_until = time.monotonic() + settings.LLM_RATE_LIMIT_COOLDOWN_SECONDS
            if provider.name == "gemini":
                self._next_primary += 1

    def _attempt_timeout(self) -> float:
        timeout = settings.LLM_TIMEOUT_SECONDS
        request = _current_request.get()
        if request is not None:
            timeout = min(timeout, request.remaining())
        return timeout

    def _record(self, call: LLMCall) -> None:
        request = _current_request.get()
        if request is not None:
            request.calls.append(call)
        level = logging.WARNING if (call.error or call.fallback_used) else logging.INFO
        logger.log(
            level,
            "llm node=%s provider=%s model=%s latency_ms=%d attempts=%d fallback=%s reason=%s error=%s",
            call.node, call.provider, call.model, call.latency_ms, call.attempts,
            call.fallback_used, call.fallback_reason, call.error,
        )

    # ── calls ──────────────────────────────────────────────────────────────

    async def invoke(self, prompt, parser, input_data: Dict[str, Any], *, node: str) -> Any:
        """Run ``prompt | llm | parser`` with the fallback policy and return the parsed output."""
        messages = await prompt.ainvoke(input_data)
        call = LLMCall(node=node)
        started = time.monotonic()
        candidates = self._candidates()
        last_code = "no_provider" if not self.providers else "rate_limited"

        for index, provider in enumerate(candidates):
            timeout = self._attempt_timeout()
            if timeout <= 0:
                last_code = "budget_exhausted"
                break
            call.attempts += 1
            try:
                message = await asyncio.wait_for(provider.llm.ainvoke(messages), timeout=timeout)
                result = await parser.ainvoke(message)
            except Exception as e:
                last_code = classify_error(e)
                self._on_failure(provider, last_code)
                if call.fallback_reason is None:
                    call.fallback_reason = last_code
                continue

            call.provider, call.model = provider.name, provider.model
            call.input_tokens, call.output_tokens = _usage(message)
            call.fallback_used = index > 0 or provider is not self._first_choice()
            if not call.fallback_used:
                call.fallback_reason = None
            call.latency_ms = int((time.monotonic() - started) * 1000)
            self._record(call)
            return result

        call.error = last_code
        call.latency_ms = int((time.monotonic() - started) * 1000)
        self._record(call)
        raise LLMUnavailableError(last_code)

    async def stream_text(self, prompt, input_data: Dict[str, Any], *, node: str) -> AsyncIterator[str]:
        """Stream the answer as text. Falls back only before the first chunk."""
        messages = await prompt.ainvoke(input_data)
        call = LLMCall(node=node)
        started = time.monotonic()
        candidates = self._candidates()
        last_code = "no_provider" if not self.providers else "rate_limited"

        for index, provider in enumerate(candidates):
            if self._attempt_timeout() <= 0:
                last_code = "budget_exhausted"
                break
            call.attempts += 1
            emitted = False
            total = None
            stream = provider.llm.astream(messages).__aiter__()
            try:
                while True:
                    timeout = self._attempt_timeout()
                    if timeout <= 0:
                        raise LLMUnavailableError("budget_exhausted")
                    try:
                        chunk = await asyncio.wait_for(stream.__anext__(), timeout=timeout)
                    except StopAsyncIteration:
                        break
                    total = chunk if total is None else total + chunk
                    text = _text_of(chunk)
                    if text:
                        emitted = True
                        yield text
            except Exception as e:
                last_code = classify_error(e)
                self._on_failure(provider, last_code)
                if call.fallback_reason is None:
                    call.fallback_reason = last_code
                if emitted:
                    call.provider, call.model, call.error = provider.name, provider.model, last_code
                    call.latency_ms = int((time.monotonic() - started) * 1000)
                    self._record(call)
                    raise LLMUnavailableError(last_code) from None
                continue
            finally:
                aclose = getattr(stream, "aclose", None)
                if aclose is not None:
                    with contextlib.suppress(Exception):
                        await aclose()

            call.provider, call.model = provider.name, provider.model
            call.input_tokens, call.output_tokens = _usage(total)
            call.fallback_used = index > 0 or provider is not self._first_choice()
            if not call.fallback_used:
                call.fallback_reason = None
            call.latency_ms = int((time.monotonic() - started) * 1000)
            self._record(call)
            return

        call.error = last_code
        call.latency_ms = int((time.monotonic() - started) * 1000)
        self._record(call)
        raise LLMUnavailableError(last_code)

    def _first_choice(self) -> Optional[Provider]:
        """The provider that would serve a call if nothing were cooling down."""
        primary = [p for p in self.providers if p.name == "gemini"]
        if primary:
            return primary[self._next_primary % len(primary)]
        return self.providers[0] if self.providers else None


llm_manager = LLMProviderManager()
