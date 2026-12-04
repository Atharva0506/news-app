"""Persist one AgentRun row per LLM call made while handling a request."""
import asyncio
import contextlib
import logging
import uuid
from typing import Optional, Set

from app.services.ai_agents.llm_manager import LLMRequest, llm_request

logger = logging.getLogger("app.services.ai_agents.run_log")

_pending: Set[asyncio.Task] = set()


@contextlib.asynccontextmanager
async def agent_run(endpoint: str, article_id: Optional[str] = None, budget_seconds: Optional[float] = None):
    """Open an LLM budget for this request and log its calls when it ends.

    The rows are written from a separate task: a client that disconnects
    cancels the response, and the log must still be saved.
    """
    with llm_request(budget_seconds) as request:
        try:
            yield request
        finally:
            if request.calls:
                task = asyncio.get_running_loop().create_task(
                    _save(request, endpoint, (article_id or "")[:128] or None)
                )
                _pending.add(task)
                task.add_done_callback(_pending.discard)


def metered_tokens(request: LLMRequest, text: str) -> int:
    """Tokens charged to the user's daily allowance: what the model generated.

    Uses the provider's count when it reports one, else ~4 characters per token.
    """
    return request.output_tokens() or max(len(text) // 4, 10)


async def flush() -> None:
    """Wait for pending log writes (tests and shutdown)."""
    if _pending:
        await asyncio.gather(*list(_pending), return_exceptions=True)


async def _save(request: LLMRequest, endpoint: str, article_id: Optional[str]) -> None:
    from app.db.session import AsyncSessionLocal
    from app.models.agent_run import AgentRun

    run_id = uuid.uuid4()
    try:
        async with AsyncSessionLocal() as session:
            for call in request.calls:
                session.add(AgentRun(
                    run_id=run_id,
                    endpoint=endpoint,
                    node=call.node,
                    article_id=article_id,
                    provider=call.provider,
                    model=call.model,
                    latency_ms=call.latency_ms,
                    input_tokens=call.input_tokens,
                    output_tokens=call.output_tokens,
                    attempts=call.attempts,
                    fallback_used=call.fallback_used,
                    fallback_reason=call.fallback_reason,
                    error=call.error,
                ))
            await session.commit()
    except Exception as e:  # the log must never break a request
        logger.error("Could not save agent run log: %s", type(e).__name__)
