"""add article_analyses table (deep-analysis cache keyed by content hash)

Additive only.

Revision ID: f2c8a4e6b1d9
Revises: e5a1f0c7d2b4
Create Date: 2026-12-05
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f2c8a4e6b1d9"
down_revision: Union[str, Sequence[str], None] = "e5a1f0c7d2b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "article_analyses",
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("content_hash"),
    )


def downgrade() -> None:
    op.drop_table("article_analyses")
