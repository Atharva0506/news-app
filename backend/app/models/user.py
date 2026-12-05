from typing import Optional, List
from datetime import datetime
from sqlalchemy import String, Boolean, DateTime, Integer, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func
import uuid

from app.db.base import Base

class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String, unique=True, index=True, nullable=False)
    hashed_password: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    full_name: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # Premium features
    is_premium: Mapped[bool] = mapped_column(Boolean, default=False)
    premium_expiry: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Plan & Trial
    plan_type: Mapped[str] = mapped_column(String, default="free", server_default=text("'free'"))  # free, trial, pro
    trial_start_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    trial_end_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Usage Limits
    deep_analysis_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    deep_analysis_last_reset: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Legacy / Other Limits
    refresh_tokens: Mapped[int] = mapped_column(Integer, default=0)
    last_news_refresh_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_summary_refresh_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Onboarding Status
    onboarding_completed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))

    # Relationships

    preferences: Mapped[Optional["UserPreference"]] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")
    ai_logs: Mapped[List["AIUsageLog"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    transactions: Mapped[List["PaymentTransaction"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    subscriptions: Mapped[List["Subscription"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    saved_chats: Mapped[List["SavedChat"]] = relationship(back_populates="user", cascade="all, delete-orphan")

    # Email Verification & Security
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # Both tokens are stored as SHA-256 hashes; only the e-mailed link has the token itself.
    verification_token: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    verification_expires: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reset_password_token: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    reset_password_expires: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Soft-delete (7-day grace period)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)



