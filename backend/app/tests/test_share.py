import pytest

from app.tests.conftest import API, register_and_login


@pytest.mark.parametrize("url", ["javascript:alert(document.cookie)", "JavaScript:alert(1)", "data:text/html,<script>x</script>", "//evil.example", "not a url"])
async def test_share_rejects_non_http_urls(client, url):
    _, headers = await register_and_login(client)
    res = await client.post(f"{API}/share/", json={"article_title": "t", "article_url": url, "analysis_json": {}}, headers=headers)
    assert res.status_code == 422


async def test_share_accepts_http_url_and_is_public(client):
    _, headers = await register_and_login(client)
    res = await client.post(
        f"{API}/share/",
        json={"article_title": "t", "article_url": "https://example.com/a", "analysis_json": {"messages": []}},
        headers=headers,
    )
    assert res.status_code == 200
    public = await client.get(f"{API}/share/{res.json()['id']}")
    assert public.status_code == 200
    assert public.json()["article_url"] == "https://example.com/a"


async def test_share_rejects_oversized_analysis(client):
    _, headers = await register_and_login(client)
    res = await client.post(
        f"{API}/share/",
        json={"article_title": "t", "article_url": "https://example.com", "analysis_json": {"x": "a" * 200_000}},
        headers=headers,
    )
    assert res.status_code == 422
