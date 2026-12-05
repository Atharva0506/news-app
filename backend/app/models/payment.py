from typing import Optional
from datetime import datetime
from sqlalchemy import String, Boolean, DateTime, Integer, BigInteger, ForeignKey, Enum as SqEnum, Float
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func
import uuid
import enum

from app.db.base import Base

class TransactionStatus(str, enum.Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

class AIUsageLog(Base):
    __tablename__ = "ai_usage_logs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    action: Mapped[str] = mapped_column(String, nullable=False) # summarize, chat, explain
    tokens_used: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped["User"] = relationship(back_populates="ai_logs")


class PaymentTransaction(Base):
    __tablename__ = "payment_transactions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    amount: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String, default="SOL")
    # Price fixed by the server when the intent is created; verification
    # compares against this, never against a client-supplied amount.
    amount_lamports: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    # Solana Pay reference key: a one-off public key the payer's transfer
    # instruction must include, binding the on-chain transfer to this intent.
    reference: Mapped[Optional[str]] = mapped_column(String, unique=True, index=True, nullable=True)
    network: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    # Validation info
    # Signature is nullable initially (created at intent stage), populated after signing
    transaction_signature: Mapped[Optional[str]] = mapped_column(String, unique=True, index=True, nullable=True)
    sender_address: Mapped[str] = mapped_column(String, nullable=True)
    status: Mapped[TransactionStatus] = mapped_column(SqEnum(TransactionStatus), default=TransactionStatus.PENDING)
    plan: Mapped[str] = mapped_column(String, default="pro", nullable=True)

    # Test mode specific
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped["User"] = relationship(back_populates="transactions")


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    start_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    end_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    transaction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payment_transactions.id", ondelete="SET NULL"), nullable=True)

    user: Mapped["User"] = relationship(back_populates="subscriptions")


