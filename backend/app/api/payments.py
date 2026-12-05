import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api import deps
from app.core.config import settings, LAMPORTS_PER_SOL
from app.core.solana import solana_service
from app.models.payment import PaymentTransaction, Subscription, TransactionStatus
from app.models.user import User
from app.schemas.payment import (
    PaymentCancel,
    PaymentIntentCreate,
    PaymentIntentResponse,
    PaymentTransaction as TransactionSchema,
    PaymentVerify,
)

logger = logging.getLogger("app.api.payments")

router = APIRouter()

PENDING_RETRY_SECONDS = 3


@router.get("/config")
async def get_payment_config() -> Any:
    """Public payment configuration. Never includes the RPC URL (it may carry an API key)."""
    return {
        "pro_plan_price": settings.PRO_PLAN_PRICE_SOL,
        "solana_network": settings.SOLANA_NETWORK,
        "mode": settings.SOLANA_MODE,
    }


async def _get_owned_intent(db: AsyncSession, payment_id, user: User, lock: bool = False) -> PaymentTransaction:
    query = select(PaymentTransaction).where(PaymentTransaction.id == payment_id)
    if lock:
        query = query.with_for_update()
    tx = (await db.execute(query)).scalars().first()
    # Same answer for "missing" and "someone else's": don't confirm other users' ids exist.
    if not tx or tx.user_id != user.id:
        raise HTTPException(status_code=404, detail="Payment not found")
    return tx


@router.post("/create", response_model=PaymentIntentResponse)
async def create_payment_intent(
    payload: PaymentIntentCreate,
    db: AsyncSession = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    """Create a PENDING payment intent priced from server config."""
    if settings.ENABLE_EMAIL_VERIFICATION and not current_user.is_verified:
        raise HTTPException(status_code=403, detail="Please verify your email address before upgrading to Pro.")

    if current_user.plan_type == "pro" and current_user.premium_expiry:
        if current_user.premium_expiry > datetime.now(timezone.utc):
            raise HTTPException(
                status_code=400,
                detail="You already have an active Pro subscription. Please wait until it expires before renewing.",
            )

    amount_lamports = settings.PLAN_PRICES_LAMPORTS[payload.plan]
    try:
        tx = PaymentTransaction(
            user_id=current_user.id,
            amount=amount_lamports / LAMPORTS_PER_SOL,
            amount_lamports=amount_lamports,
            reference=solana_service.new_reference(),
            network=settings.SOLANA_NETWORK,
            status=TransactionStatus.PENDING,
            transaction_signature=None,
            is_test=(solana_service.mode == "TEST"),
            plan=payload.plan,
        )
        db.add(tx)
        await db.commit()
        await db.refresh(tx)
    except Exception:
        logger.exception("Failed to create payment intent")
        raise HTTPException(status_code=500, detail="Payment initialization failed. Please try again.")

    return PaymentIntentResponse(
        payment_id=tx.id,
        address=solana_service.pay_to_address(),
        reference=tx.reference,
        mode=solana_service.mode,
        amount_sol=tx.amount,
        amount_lamports=amount_lamports,
        network=settings.SOLANA_NETWORK,
    )


@router.post(
    "/verify",
    response_model=TransactionSchema,
    responses={202: {"description": "Not confirmed on chain yet; retry after `retry_after_seconds`."}},
)
async def verify_payment(
    payload: PaymentVerify,
    db: AsyncSession = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    """
    Verify the on-chain payment for an intent and activate Pro.
    Returns 200 with the transaction, or 202 {"status": "pending"} if the
    transfer isn't confirmed yet (the client should retry).
    """
    # Row lock: two concurrent verifies of one intent can't both grant Pro.
    tx = await _get_owned_intent(db, payload.payment_id, current_user, lock=True)

    if tx.status == TransactionStatus.COMPLETED:
        return tx
    if tx.status != TransactionStatus.PENDING:
        raise HTTPException(status_code=409, detail="This payment is no longer open. Please start a new one.")
    if not tx.reference or not tx.amount_lamports:
        # Created before server-side pricing existed; can't be verified safely.
        raise HTTPException(status_code=409, detail="This payment has expired. Please start a new one.")
    if solana_service.mode == "REAL" and not payload.sender_address:
        raise HTTPException(status_code=422, detail="sender_address is required")

    signature = payload.transaction_signature
    if signature:
        used = await db.execute(
            select(PaymentTransaction.id).where(
                PaymentTransaction.transaction_signature == signature, PaymentTransaction.id != tx.id
            )
        )
        if used.first():
            logger.warning("Signature reuse attempt for payment %s", tx.id)
            raise HTTPException(status_code=409, detail="This transaction has already been used.")

    result = await solana_service.verify_payment(
        signature=signature,
        sender_address=payload.sender_address,
        reference=tx.reference,
        amount_lamports=tx.amount_lamports,
        intent_created_at=tx.created_at,
    )

    if result.status == "pending":
        await db.rollback()  # release the row lock while the client waits
        return JSONResponse(
            status_code=202,
            content={
                "status": "pending",
                "detail": "Payment not confirmed yet. Retrying shortly.",
                "retry_after_seconds": PENDING_RETRY_SECONDS,
            },
        )
    if result.status == "rejected":
        logger.warning("Payment %s rejected: %s", tx.id, result.reason)
        await db.rollback()
        raise HTTPException(status_code=400, detail="This transaction does not match this payment. If you sent SOL, contact support with the transaction signature.")

    tx.transaction_signature = result.signature
    tx.sender_address = payload.sender_address or "TEST_WALLET"
    tx.status = TransactionStatus.COMPLETED

    expiry = datetime.now(timezone.utc) + timedelta(days=settings.PRO_PLAN_DURATION_DAYS)
    db.add(Subscription(user_id=current_user.id, end_date=expiry, is_active=True, transaction_id=tx.id))

    current_user.is_premium = True
    current_user.premium_expiry = expiry
    current_user.plan_type = "pro"
    current_user.trial_start_date = None
    current_user.trial_end_date = None
    db.add(current_user)

    try:
        await db.commit()
    except IntegrityError:
        # Unique signature constraint: another intent claimed it concurrently.
        await db.rollback()
        logger.warning("Signature already recorded on another payment (payment %s)", tx.id)
        raise HTTPException(status_code=409, detail="This transaction has already been used.")
    await db.refresh(tx)
    logger.info("Payment %s verified on %s", tx.id, tx.network)
    return tx


@router.post("/cancel", response_model=TransactionSchema)
async def cancel_payment(
    payload: PaymentCancel,
    db: AsyncSession = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    """Mark a payment intent as CANCELLED (e.g. user rejected the wallet popup)."""
    tx = await _get_owned_intent(db, payload.payment_id, current_user, lock=True)
    if tx.status == TransactionStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Cannot cancel completed transaction")

    tx.status = TransactionStatus.CANCELLED
    db.add(tx)
    await db.commit()
    await db.refresh(tx)
    return tx


@router.get("/status", response_model=TransactionSchema)
async def check_transaction_status(
    signature: Optional[str] = None,
    payment_id: Optional[UUID] = None,
    db: AsyncSession = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    """Check the status of one of the current user's transactions."""
    if payment_id:
        query = select(PaymentTransaction).where(PaymentTransaction.id == payment_id)
    elif signature:
        query = select(PaymentTransaction).where(PaymentTransaction.transaction_signature == signature)
    else:
        raise HTTPException(status_code=400, detail="Provide signature or payment_id")

    tx = (await db.execute(query)).scalars().first()
    if not tx or tx.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return tx


@router.get("/history", response_model=list[TransactionSchema])
async def get_payment_history(
    skip: int = 0,
    limit: int = 50,
    db: AsyncSession = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    """Payment history for the current user."""
    result = await db.execute(
        select(PaymentTransaction)
        .where(PaymentTransaction.user_id == current_user.id)
        .order_by(PaymentTransaction.created_at.desc())
        .offset(skip)
        .limit(min(limit, 100))
    )
    return result.scalars().all()
