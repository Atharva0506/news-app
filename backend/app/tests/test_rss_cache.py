"""A 304 Not Modified keeps a source's articles, and an empty aggregate is not cached."""
import httpx

from app.services.providers import ArticleResult
from app.services.providers import aggregator as aggregator_module
from app.services.providers.aggregator import NewsAggregator
from app.services.providers.rss_provider import RSSProvider, rss_provider

RSS = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>T</title>
<item><title>First story</title><link>https://example.com/1</link><description>One</description></item>
<item><title>Second story</title><link>https://example.com/2</link><description>Two</description></item>
</channel></rss>"""


async def test_not_modified_returns_the_previous_articles():
    seen_headers = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers.get("If-None-Match"))
        if request.headers.get("If-None-Match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, text=RSS, headers={"ETag": '"v1"'})

    provider = RSSProvider()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        first = await provider._fetch_feed(client, "https://feeds.example/rss", "Example", "technology")
        second = await provider._fetch_feed(client, "https://feeds.example/rss", "Example", "technology")

    assert [a.title for a in first] == ["First story", "Second story"]
    assert seen_headers == [None, '"v1"']  # the second request was conditional...
    assert [a.title for a in second] == ["First story", "Second story"]  # ...and kept the articles


async def test_no_conditional_request_without_articles_to_fall_back_on():
    def handler(request: httpx.Request) -> httpx.Response:
        assert "If-None-Match" not in request.headers
        return httpx.Response(200, text=RSS, headers={"ETag": '"v1"'})

    provider = RSSProvider()
    provider._etag_cache["https://feeds.example/rss"] = ('"v1"', None)  # etag but no stored articles
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        articles = await provider._fetch_feed(client, "https://feeds.example/rss", "Example", "technology")
    assert len(articles) == 2


async def test_empty_feed_is_not_cached(monkeypatch):
    monkeypatch.setattr(aggregator_module, "_cache", {})
    results = [[], [ArticleResult(title="Back", url="https://example.com/b")]]

    async def fake_fetch(**kwargs):
        return results.pop(0)

    monkeypatch.setattr(rss_provider, "fetch_articles", fake_fetch)
    aggregator = NewsAggregator()

    assert await aggregator.fetch_feed(category="tech-test") == []
    # The empty result was not cached, so the next call fetches again.
    assert [a.title for a in await aggregator.fetch_feed(category="tech-test")] == ["Back"]
