"""add users.verification_expires (verification links expire after 24 hours)

Additive only.

Revision ID: a7d3e9b2c4f1
Revises: f2c8a4e6b1d9
Create Date: 2026-12-05
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a7d3e9b2c4f1"
down_revision: Union[str, Sequence[str], None] = "f2c8a4e6b1d9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("verification_expires", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "verification_expires")
