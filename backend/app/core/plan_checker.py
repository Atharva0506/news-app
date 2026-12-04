from datetime import datetime, timezone
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.user import User

async def check_plan_expiration(user: User, db: AsyncSession) -> User:
    """
    Downgrades an expired trial or Pro subscription to 'free'.
    Called for every authenticated request (see deps.get_current_user).
    """
    now = datetime.now(timezone.utc)
    expired = (
        (user.plan_type == "trial" and user.trial_end_date and now > user.trial_end_date)
        or (user.plan_type == "pro" and user.premium_expiry and now > user.premium_expiry)
    )
    if expired:
        user.plan_type = "free"
        user.is_premium = False
        user.premium_expiry = None
        db.add(user)
        await db.commit()
        await db.refresh(user)
    return user


# Kept for existing callers.
check_trial_expiration = check_plan_expiration

DAILY_TOKEN_LIMITS = {"free": 1_000, "trial": 10_000, "pro": 10_000}
# Deep analysis has its own per-day count limit, so its tokens are not metered here.
TOKEN_METERED_ACTIONS = ("ask_ai", "feed_summary", "support_chat")


def daily_token_limit(plan_type: str) -> int:
    return DAILY_TOKEN_LIMITS.get(plan_type, DAILY_TOKEN_LIMITS["free"])


def start_of_utc_day(now: datetime | None = None) -> datetime:
    """Daily limits reset at midnight UTC."""
    now = now or datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


async def tokens_used_today(user: User, db: AsyncSession) -> int:
    from sqlalchemy import func, select
    from app.models.payment import AIUsageLog

    result = await db.execute(
        select(func.coalesce(func.sum(AIUsageLog.tokens_used), 0))
        .where(AIUsageLog.user_id == user.id)
        .where(AIUsageLog.action.in_(TOKEN_METERED_ACTIONS))
        .where(AIUsageLog.created_at >= start_of_utc_day())
    )
    return int(result.scalar() or 0)


async def assert_token_budget(user: User, db: AsyncSession) -> None:
    """Refuse an AI call before it is made once today's token allowance is used up.

    The check happens before the call, so one call may finish slightly over the limit.
    """
    limit = daily_token_limit(user.plan_type)
    if await tokens_used_today(user, db) >= limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "error_code": "AI_TOKEN_LIMIT",
                "message": f"You have used today's {limit:,} AI tokens. The limit resets at midnight UTC.",
            },
        )


def _get_deep_analysis_limit(plan_type: str) -> int:
    """Returns the daily deep analysis limit for a plan."""
    if plan_type == "pro":
        return 3
    if plan_type == "trial":
        return 1
    return 0

async def assert_deep_analysis_access(user: User, db: AsyncSession):
    """
    Enforces Deep Analysis limits:
    - Pro: 3 per day
    - Trial: 1 per day
    - Free: 0 (Locked)
    """
    user = await check_trial_expiration(user, db)

    if user.plan_type == "free":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error_code": "PLAN_LIMIT_REACHED", "message": "Upgrade to Pro to unlock Deep Analysis."}
        )

    limit = _get_deep_analysis_limit(user.plan_type)

    # Reset counter if day changed
    now = datetime.now(timezone.utc)
    if user.deep_analysis_last_reset:
        if user.deep_analysis_last_reset.date() < now.date():
            user.deep_analysis_count = 0
            user.deep_analysis_last_reset = now
            db.add(user)
            await db.commit()
    else:
        user.deep_analysis_last_reset = now
        user.deep_analysis_count = 0
        db.add(user)
        await db.commit()

    if user.deep_analysis_count >= limit:
        if user.plan_type == "trial":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"error_code": "TRIAL_LIMIT_REACHED", "message": "Trial limit: 1 deep analysis/day. Upgrade to Pro for 3/day."}
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"error_code": "PRO_LIMIT_REACHED", "message": "Daily limit reached (3/day). Try again tomorrow."}
            )

    return True

async def increment_deep_analysis_usage(user: User, db: AsyncSession):
    """
    Increments the usage user counter.
    """
    user.deep_analysis_count += 1
    user.deep_analysis_last_reset = datetime.now(timezone.utc)
    db.add(user)
    await db.commit()
