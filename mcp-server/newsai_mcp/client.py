"""A narrow HTTP client for the NewsAI API.

It can only reach the endpoints listed in ``READ_PATHS`` (GET) and the one
analysis endpoint (POST /ai/process). There is no generic request method, so
no tool can create, change or delete data through it.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

DEFAULT_API_URL = "http://localhost:8000/api/v1"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

# Every path the client may GET. Keys are names used by the tools.
READ_PATHS = {
    "explore_feed": "/explore/feed",
    "explore_categories": "/explore/categories",
    "my_feed": "/news/feed",
    "my_usage": "/auth/me/usage",
}
ANALYZE_PATH = "/ai/process"


class NewsAIError(Exception):
    """A failure whose message is safe to show to the model and the user."""


@dataclass(frozen=True)
class Config:
    api_url: str
    access_token: str | None
    timeout_seconds: float
    analysis_timeout_seconds: float

    @classmethod
    def from_env(cls) -> Config:
        return cls(
            api_url=os.environ.get("NEWSAI_API_URL", DEFAULT_API_URL).rstrip("/"),
            access_token=os.environ.get("NEWSAI_ACCESS_TOKEN") or None,
            timeout_seconds=float(os.environ.get("NEWSAI_TIMEOUT_SECONDS", "20")),
            # The server gives one analysis up to 60s of LLM time (LLM_REQUEST_BUDGET_SECONDS).
            analysis_timeout_seconds=float(os.environ.get("NEWSAI_ANALYSIS_TIMEOUT_SECONDS", "90")),
        )

    def validate(self) -> None:
        url = urlparse(self.api_url)
        if url.scheme not in ("http", "https") or not url.hostname:
            raise ValueError("NEWSAI_API_URL must be an http(s) URL")
        if self.access_token and url.scheme != "https" and url.hostname not in LOCAL_HOSTS:
            # Never send the token in clear text to a remote host.
            raise ValueError("NEWSAI_API_URL must use https when NEWSAI_ACCESS_TOKEN is set")


class NewsAIClient:
    def __init__(self, config: Config, transport: httpx.AsyncBaseTransport | None = None):
        config.validate()
        self.config = config
        self._http = httpx.AsyncClient(
            base_url=config.api_url,
            timeout=config.timeout_seconds,
            transport=transport,
            headers={"User-Agent": "newsai-mcp"},
        )

    @property
    def has_token(self) -> bool:
        return self.config.access_token is not None

    def _auth(self, required: bool) -> dict[str, str]:
        """The token header for endpoints that need it; public endpoints never get the token."""
        if not required:
            return {}
        if not self.config.access_token:
            raise NewsAIError(
                "This tool needs a NewsAI account: set NEWSAI_ACCESS_TOKEN in the MCP server's environment."
            )
        return {"Authorization": f"Bearer {self.config.access_token}"}

    async def get(self, name: str, params: dict[str, Any] | None = None, *, auth: bool = False) -> Any:
        path = READ_PATHS[name]  # KeyError for anything not on the list
        try:
            response = await self._http.get(path, params=params, headers=self._auth(auth))
        except httpx.HTTPError as e:
            raise NewsAIError(f"NewsAI API unreachable ({type(e).__name__}).") from None
        _raise_for_status(response)
        return response.json()

    async def analyze(self, article: dict[str, Any]) -> dict[str, Any]:
        """Run the server's analysis pipeline on one article and return its result.

        The endpoint streams server-sent events; the last ``complete`` event holds
        the result, an ``error`` event a safe error message.
        """
        try:
            async with self._http.stream(
                "POST",
                ANALYZE_PATH,
                json=article,
                headers=self._auth(True),
                timeout=self.config.analysis_timeout_seconds,
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    _raise_for_status(response)
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[len("data: "):])
                    if event.get("status") == "complete":
                        return event["article"]
                    if event.get("status") == "error":
                        raise NewsAIError(event.get("message") or "The analysis failed.")
        except httpx.HTTPError as e:
            raise NewsAIError(f"NewsAI API unreachable ({type(e).__name__}).") from None
        raise NewsAIError("The analysis ended without a result.")

    async def aclose(self) -> None:
        await self._http.aclose()


def _raise_for_status(response: httpx.Response) -> None:
    if response.status_code < 400:
        return
    if response.status_code == 401:
        raise NewsAIError("NEWSAI_ACCESS_TOKEN is missing, invalid or expired. Log in to NewsAI and copy a new one.")
    detail = None
    try:
        body = response.json()
        detail = body.get("detail")
        if isinstance(detail, dict):
            detail = detail.get("message")
    except (ValueError, AttributeError):
        pass
    if response.status_code in (403, 404, 429) and isinstance(detail, str):
        raise NewsAIError(detail)  # e.g. a plan limit; the server writes these for users
    raise NewsAIError(f"NewsAI API error (HTTP {response.status_code}).")
