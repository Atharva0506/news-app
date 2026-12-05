"""add reference, amount_lamports and network to payment_transactions

Additive only: existing rows keep NULLs and are treated as legacy intents.

Revision ID: b7e4c2a91d30
Revises: c3f9d8e2a417
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b7e4c2a91d30"
down_revision: Union[str, Sequence[str], None] = "c3f9d8e2a417"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("payment_transactions", sa.Column("amount_lamports", sa.BigInteger(), nullable=True))
    op.add_column("payment_transactions", sa.Column("reference", sa.String(), nullable=True))
    op.add_column("payment_transactions", sa.Column("network", sa.String(), nullable=True))
    op.create_index(
        op.f("ix_payment_transactions_reference"), "payment_transactions", ["reference"], unique=True
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_payment_transactions_reference"), table_name="payment_transactions")
    op.drop_column("payment_transactions", "network")
    op.drop_column("payment_transactions", "reference")
    op.drop_column("payment_transactions", "amount_lamports")
