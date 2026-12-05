"""
Shareable Analysis API — public read, authenticated write.
"""

import json
import logging
import uuid
from typing import Any, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api import deps
from app.models.user import User
from app.models.share import SharedAnalysis

logger = logging.getLogger("app.api.share")
router = APIRouter()


MAX_ANALYSIS_BYTES = 100_000


class ShareCreate(BaseModel):
    article_title: str = Field(max_length=500)
    article_url: str = Field(max_length=2048)
    analysis_json: dict  # The full analysis JSON blob

    @field_validator("article_url")
    @classmethod
    def http_url_only(cls, v: str) -> str:
        # Rendered as a link on a public page: javascript:/data: URLs would be stored XSS.
        parsed = urlparse(v.strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("article_url must be an http(s) URL")
        return v.strip()

    @field_validator("analysis_json")
    @classmethod
    def bounded_size(cls, v: dict) -> dict:
        if len(json.dumps(v, default=str)) > MAX_ANALYSIS_BYTES:
            raise ValueError("analysis is too large to share")
        return v


class ShareResponse(BaseModel):
    id: str
    article_title: str
    article_url: str
    analysis: dict
    view_count: int
    created_at: str


@router.post("/")
async def create_share(
    payload: ShareCreate,
    db: AsyncSession = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> dict:
    """Create a shareable link for an article analysis (auth required)."""
    shared = SharedAnalysis(
        article_title=payload.article_title,
        article_url=payload.article_url,
        analysis_json=payload.analysis_json,
    )
    db.add(shared)
    await db.commit()
    await db.refresh(shared)

    return {"id": str(shared.id), "url": f"/share/{shared.id}"}


@router.get("/{analysis_id}")
async def get_shared_analysis(
    analysis_id: str,
    db: AsyncSession = Depends(deps.get_db),
) -> dict:
    """Public endpoint — returns a shared analysis by ID."""
    try:
        uid = uuid.UUID(analysis_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Analysis not found")

    result = await db.execute(select(SharedAnalysis).where(SharedAnalysis.id == uid))
    shared = result.scalars().first()

    if not shared:
        raise HTTPException(status_code=404, detail="Analysis not found")

    # Increment view count
    shared.view_count = (shared.view_count or 0) + 1
    await db.commit()

    return {
        "id": str(shared.id),
        "article_title": shared.article_title,
        "article_url": shared.article_url,
        "analysis": shared.analysis_json,
        "view_count": shared.view_count,
        "created_at": shared.created_at.isoformat(),
    }
