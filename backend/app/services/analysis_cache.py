"""Deep-analysis results stored by content hash (survives restarts, shared across workers)."""
import hashlib
import logging
from typing import Optional

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.article_analysis import ArticleAnalysis

logger = logging.getLogger("app.services.analysis_cache")


def content_hash(title: Optional[str], content: Optional[str]) -> str:
    text = (title or "").strip() + "\x00" + (content or "").strip()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def get_analysis(db: AsyncSession, key: str) -> Optional[dict]:
    row = (await db.execute(select(ArticleAnalysis).where(ArticleAnalysis.content_hash == key))).scalars().first()
    return dict(row.result) if row else None


async def save_analysis(db: AsyncSession, key: str, result: dict) -> None:
    try:
        await db.execute(
            insert(ArticleAnalysis).values(content_hash=key, result=result).on_conflict_do_nothing()
        )
        await db.commit()
    except Exception as e:  # a cache write must not fail the request
        await db.rollback()
        logger.error("Could not store analysis: %s", type(e).__name__)
