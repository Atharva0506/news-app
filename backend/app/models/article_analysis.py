from datetime import datetime

from sqlalchemy import JSON, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.db.base import Base


class ArticleAnalysis(Base):
    """A complete deep-analysis result, shared by everyone who analyses the same text.

    Keyed by a SHA-256 of the article's title and text, so a client cannot
    attach a result to an article it did not send. Degraded results are never stored.
    """

    __tablename__ = "article_analyses"

    content_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
