from uuid import uuid4

import httpx
import pytest

from tests.conftest import MockFeedRepository, MockHttpClient


@pytest.mark.asyncio
async def test_feed_requires_one_trusted_origin(
    client: httpx.AsyncClient, mock_http: MockHttpClient, mock_repo: MockFeedRepository
) -> None:
    key = ("Idempotency-Key", str(uuid4()))
    origin = ("Origin", "https://puppet.2501.dev")
    for headers in [
        [],
        [("Origin", "null")],
        [("Origin", "http://puppet.2501.dev")],
        [("Origin", "https://puppet.2501.dev.example.org")],
        [origin, origin],
        [origin, ("Host", "other.example.org")],
        [
            ("Origin", "http://127.0.0.1:8000"),
            ("Host", "127.0.0.1:8000"),
            ("X-Forwarded-For", "127.0.0.1"),
        ],
    ]:
        response = await client.post("/feed", headers=[key, *headers])
        assert response.status_code == 403
        assert response.headers["cache-control"] == "no-store"
    assert mock_http.calls == []
    assert mock_repo.feeds == []


@pytest.mark.asyncio
async def test_direct_timer_request(
    client: httpx.AsyncClient, mock_http: MockHttpClient
) -> None:
    target = "http://127.0.0.1:8000"
    response = await client.post(
        f"{target}/feed", headers={"Origin": target, "Idempotency-Key": str(uuid4())}
    )
    assert response.status_code == 200
    assert len(mock_http.calls) == 1


@pytest.mark.asyncio
async def test_security_headers_cover_page_assets_history_and_errors(
    client: httpx.AsyncClient,
) -> None:
    for path, status in [
        ("/", 200),
        ("/static/script.js", 200),
        ("/times", 200),
        ("/feed", 405),
        ("/log", 405),
        ("/missing", 404),
    ]:
        response = await client.get(path)
        assert response.status_code == status
        headers = response.headers
        policy = headers["content-security-policy"]
        assert "default-src 'none'" in policy
        assert "frame-ancestors 'none'" in policy
        assert "script-src 'self'" in policy
        assert "unsafe-" not in policy
        assert headers["x-frame-options"] == "DENY"
        assert headers["referrer-policy"] == "no-referrer"
        assert headers["x-content-type-options"] == "nosniff"
        if not path.startswith("/static/"):
            assert headers["cache-control"] == "no-store"
