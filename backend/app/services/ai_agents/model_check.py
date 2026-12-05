"""Live check that every configured LLM provider and model still answers.

Run from ``backend/`` (locally, in a Render shell or a one-off job):

    python -m app.services.ai_agents.model_check

It sends one short prompt to each provider directly (no fallback), prints one
line per provider with the error code only (never keys or messages) and exits
non-zero if any provider fails.
"""
import asyncio
import sys
import time
from typing import List

from langchain_core.messages import HumanMessage

from app.services.ai_agents.llm_manager import Provider, classify_error

PROBE = [HumanMessage(content="Reply with the single word OK.")]


async def check_providers(providers: List[Provider], timeout: float = 20.0) -> List[dict]:
    results = []
    for p in providers:
        started = time.monotonic()
        try:
            await asyncio.wait_for(p.llm.ainvoke(PROBE), timeout)
            error = None
        except Exception as e:  # noqa: BLE001 - every failure is reported as a code
            error = classify_error(e)
        results.append({
            "provider": p.name,
            "model": p.model,
            "ok": error is None,
            "error": error,
            "latency_ms": int((time.monotonic() - started) * 1000),
        })
    return results


def main() -> int:
    from app.services.ai_agents.llm_manager import llm_manager

    if not llm_manager.providers:
        print("no LLM providers configured")
        return 1
    results = asyncio.run(check_providers(llm_manager.providers))
    for i, r in enumerate(results, 1):
        status = "ok" if r["ok"] else f"FAILED ({r['error']})"
        print(f"{i}. {r['provider']} {r['model']}: {status} in {r['latency_ms']} ms")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
