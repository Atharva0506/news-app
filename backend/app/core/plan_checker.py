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

def _deep_analysis_limit_error(plan_type: str) -> HTTPException:
    if plan_type == "trial":
        return HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error_code": "TRIAL_LIMIT_REACHED", "message": "Trial limit: 1 deep analysis/day. Upgrade to Pro for 3/day."}
        )
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={"error_code": "PRO_LIMIT_REACHED", "message": "Daily limit reached (3/day). Try again tomorrow."}
    )


async def reserve_deep_analysis(user: User, db: AsyncSession) -> None:
    """Take one of today's deep analyses (Pro 3, trial 1, free 0).

    The check and the increment are one conditional UPDATE, so parallel
    requests cannot all pass the check. Give it back with
    release_deep_analysis() when the analysis does not complete.
    """
    from sqlalchemy import or_, update

    user = await check_plan_expiration(user, db)
    if user.plan_type == "free":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error_code": "PLAN_LIMIT_REACHED", "message": "Upgrade to Pro to unlock Deep Analysis."}
        )
    limit = _get_deep_analysis_limit(user.plan_type)
    now = datetime.now(timezone.utc)

    # First analysis of a new UTC day: start counting again.
    await db.execute(
        update(User)
        .where(User.id == user.id)
        .where(or_(User.deep_analysis_last_reset.is_(None), User.deep_analysis_last_reset < start_of_utc_day(now)))
        .values(deep_analysis_count=0, deep_analysis_last_reset=now)
    )
    result = await db.execute(
        update(User)
        .where(User.id == user.id, User.deep_analysis_count < limit)
        .values(deep_analysis_count=User.deep_analysis_count + 1, deep_analysis_last_reset=now)
        .returning(User.deep_analysis_count)
    )
    reserved = result.scalar_one_or_none()
    await db.commit()
    await db.refresh(user)
    if reserved is None:
        raise _deep_analysis_limit_error(user.plan_type)


async def release_deep_analysis(user: User, db: AsyncSession) -> None:
    """Give back a reservation for an analysis that failed or came back partial."""
    from sqlalchemy import update

    await db.execute(
        update(User)
        .where(User.id == user.id, User.deep_analysis_count > 0)
        .values(deep_analysis_count=User.deep_analysis_count - 1)
    )
    await db.commit()
