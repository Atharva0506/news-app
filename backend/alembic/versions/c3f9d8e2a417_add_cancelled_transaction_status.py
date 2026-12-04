"""add CANCELLED to the transactionstatus enum

The initial migration created the enum without CANCELLED, so
POST /payments/cancel always failed with a 500. Additive only.

Revision ID: c3f9d8e2a417
Revises: a1b2c3d4e5f6
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op

revision: str = "c3f9d8e2a417"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ADD VALUE can't be used inside the transaction that adds it; run it on its own.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE transactionstatus ADD VALUE IF NOT EXISTS 'CANCELLED'")


def downgrade() -> None:
    # Postgres can't drop an enum value without recreating the type; leaving it is harmless.
    pass
