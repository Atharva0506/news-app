"""Admin-only views of the agent run log: recent failures and cost per day."""
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Date, Integer, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.core.config import settings
from app.models.agent_run import AgentRun
from app.models.user import User

router = APIRouter()


def _prices(provider: Optional[str]) -> Optional[tuple[float, float]]:
    pairs = {
        "gemini": (settings.GEMINI_USD_PER_MTOK_INPUT, settings.GEMINI_USD_PER_MTOK_OUTPUT),
        "groq": (settings.GROQ_USD_PER_MTOK_INPUT, settings.GROQ_USD_PER_MTOK_OUTPUT),
    }
    pair = pairs.get(provider or "")
    if pair is None or pair[0] is None or pair[1] is None:
        return None
    return pair


@router.get("/agent-runs/failures")
async def agent_run_failures(
    days: int = Query(7, ge=1, le=90),
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(deps.get_db),
    _: User = Depends(deps.get_current_active_superuser),
) -> Any:
    """LLM calls that failed, or only succeeded through the fallback, newest first."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (await db.execute(
        select(AgentRun)
        .where(AgentRun.created_at >= since)
        .where(or_(AgentRun.error.is_not(None), AgentRun.fallback_used.is_(True)))
        .order_by(AgentRun.created_at.desc())
        .limit(limit)
    )).scalars().all()
    return [
        {
            "created_at": r.created_at,
            "run_id": r.run_id,
            "endpoint": r.endpoint,
            "node": r.node,
            "article_id": r.article_id,
            "provider": r.provider,
            "model": r.model,
            "latency_ms": r.latency_ms,
            "attempts": r.attempts,
            "fallback_used": r.fallback_used,
            "fallback_reason": r.fallback_reason,
            "error": r.error,
        }
        for r in rows
    ]


@router.get("/agent-runs/daily")
async def agent_run_daily(
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(deps.get_db),
    _: User = Depends(deps.get_current_active_superuser),
) -> Any:
    """Calls, failures, fallbacks, tokens and (if prices are set) cost per UTC day and provider."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    day = cast(func.timezone("UTC", AgentRun.created_at), Date)
    rows = (await db.execute(
        select(
            day.label("day"),
            AgentRun.provider,
            func.count().label("calls"),
            func.sum(cast(AgentRun.error.is_not(None), Integer)).label("failed"),
            func.sum(cast(AgentRun.fallback_used, Integer)).label("fallbacks"),
            func.coalesce(func.sum(AgentRun.input_tokens), 0).label("input_tokens"),
            func.coalesce(func.sum(AgentRun.output_tokens), 0).label("output_tokens"),
            func.avg(AgentRun.latency_ms).label("avg_latency_ms"),
        )
        .where(AgentRun.created_at >= since)
        .group_by(day, AgentRun.provider)
        .order_by(day.desc(), AgentRun.provider)
    )).all()

    out = []
    for r in rows:
        prices = _prices(r.provider)
        cost = None
        if prices is not None:
            cost = round((r.input_tokens * prices[0] + r.output_tokens * prices[1]) / 1_000_000, 6)
        out.append({
            "day": r.day.isoformat(),
            "provider": r.provider,  # null = every attempt failed
            "calls": r.calls,
            "failed": int(r.failed or 0),
            "fallbacks": int(r.fallbacks or 0),
            "input_tokens": int(r.input_tokens),
            "output_tokens": int(r.output_tokens),
            "avg_latency_ms": int(r.avg_latency_ms or 0),
            "cost_usd": cost,
        })
    return out
