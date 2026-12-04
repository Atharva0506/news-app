from typing import Literal, Optional
from uuid import UUID
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field
from app.models.payment import TransactionStatus


class PaymentIntentCreate(BaseModel):
    plan: Literal["pro"] = "pro"
    # Ignored. Older frontends still send it; the price always comes from server config.
    amount: Optional[float] = None


class PaymentIntentResponse(BaseModel):
    payment_id: UUID
    address: str
    reference: str
    mode: str
    amount_sol: float
    amount_lamports: int
    network: str


class PaymentVerify(BaseModel):
    payment_id: UUID
    # Optional: if the browser lost the signature, the server finds the
    # transfer by the intent's reference key.
    transaction_signature: Optional[str] = Field(default=None, max_length=128)
    sender_address: Optional[str] = Field(default=None, max_length=64)
    # Ignored. Kept so older frontends don't get a validation error.
    amount: Optional[float] = None


class PaymentCancel(BaseModel):
    payment_id: UUID


class PaymentTransaction(BaseModel):
    id: UUID
    amount: float
    currency: str
    transaction_signature: Optional[str] = None
    sender_address: Optional[str] = None
    status: TransactionStatus
    plan: Optional[str] = "pro"
    is_test: bool = False
    network: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
