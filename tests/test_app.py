from http import HTTPStatus
from unittest.mock import patch
from uuid import uuid4

import aiohttp
import httpx
import pytest
from freezegun import freeze_time

from catfeeder import app as app_module
from tests.conftest import MockFeedRepository, MockHttpClient

ORIGIN = "https://puppet.2501.dev"
FROZEN_TIME = "2024-02-15T12:00:00+00:00"


@pytest.mark.asyncio
async def test_reject_unkeyed_or_ambiguous_commands(
    client: httpx.AsyncClient, mock_http: MockHttpClient
) -> None:
    assert (await client.get("/feed")).status_code == 405
    key = ("Idempotency-Key", str(uuid4()))
    for headers in [[], [("Idempotency-Key", "bad")], [key, key]]:
        assert (
            await client.post("/feed", headers=[("Origin", ORIGIN), *headers])
        ).status_code == 400
    assert not mock_http.calls


@pytest.mark.asyncio
async def test_replay_after_lost_response(
    client: httpx.AsyncClient, mock_http: MockHttpClient, mock_repo: MockFeedRepository
) -> None:
    key = str(uuid4())
    headers = {"Origin": ORIGIN, "Idempotency-Key": key}
    mock_http.error = aiohttp.ServerDisconnectedError()
    response = await client.post("/feed", headers=headers)
    assert response.json()["detail"] == "급식 여부 미확인"
    assert not mock_repo.feeds
    mock_http.error = None
    for _ in range(2):
        response = await client.post("/feed", headers=headers)
        assert response.status_code == 200
        assert response.json()["feed_time"] == mock_repo.feeds[0]
    assert len(mock_http.calls) == 2
    assert mock_http.calls[0] == mock_http.calls[1]
    url, sent_key = mock_http.calls[0]
    assert url.endswith("/feed") and sent_key == key
    assert len(mock_repo.feeds) == 1


@pytest.mark.asyncio
async def test_feed_success_logs_time(
    client: httpx.AsyncClient,
    mock_http: MockHttpClient,
    mock_repo: MockFeedRepository,
) -> None:
    response = await client.post(
        "/feed", headers={"Origin": ORIGIN, "Idempotency-Key": str(uuid4())}
    )

    assert response.status_code == HTTPStatus.OK
    assert len(mock_http.calls) == 1
    assert len(mock_repo.feeds) == 1


@pytest.mark.asyncio
async def test_feed_failure_returns_error(
    client: httpx.AsyncClient,
    mock_http: MockHttpClient,
    mock_repo: MockFeedRepository,
) -> None:
    mock_http.status = HTTPStatus.SERVICE_UNAVAILABLE

    response = await client.post(
        "/feed", headers={"Origin": ORIGIN, "Idempotency-Key": str(uuid4())}
    )

    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert response.json()["detail"] == "급식기 작동 불가"
    assert len(mock_repo.feeds) == 0


@pytest.mark.asyncio
async def test_feed_connection_failure_does_not_log(
    client: httpx.AsyncClient,
    mock_http: MockHttpClient,
    mock_repo: MockFeedRepository,
) -> None:
    mock_http.error = aiohttp.ClientConnectorError(None, OSError("connection refused"))

    response = await client.post(
        "/feed", headers={"Origin": ORIGIN, "Idempotency-Key": str(uuid4())}
    )

    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert response.json()["detail"] == "급식기 연결 실패"
    assert mock_repo.feeds == []


@pytest.mark.asyncio
async def test_feed_timeout_does_not_log(
    client: httpx.AsyncClient,
    mock_http: MockHttpClient,
    mock_repo: MockFeedRepository,
) -> None:
    mock_http.error = TimeoutError()

    response = await client.post(
        "/feed", headers={"Origin": ORIGIN, "Idempotency-Key": str(uuid4())}
    )

    assert response.status_code == HTTPStatus.GATEWAY_TIMEOUT
    assert response.json()["detail"] == "급식 여부 미확인"
    assert mock_repo.feeds == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "message"),
    [
        (HTTPStatus.CONFLICT, "이미 급식 중"),
        (HTTPStatus.BAD_GATEWAY, "급식 실패 (HTTP 502)"),
    ],
)
async def test_feed_device_http_error_does_not_log(
    status: HTTPStatus,
    message: str,
    client: httpx.AsyncClient,
    mock_http: MockHttpClient,
    mock_repo: MockFeedRepository,
) -> None:
    mock_http.status = status

    response = await client.post(
        "/feed", headers={"Origin": ORIGIN, "Idempotency-Key": str(uuid4())}
    )

    assert response.status_code == status
    assert response.json()["detail"] == message
    assert mock_repo.feeds == []


@pytest.mark.asyncio
async def test_log_adds_feed_time(
    client: httpx.AsyncClient,
    mock_repo: MockFeedRepository,
) -> None:
    with patch.object(app_module.secret, "ENDPOINT", "http://127.0.0.1/"):
        response = await client.post("/log")

    assert response.status_code == HTTPStatus.OK
    assert len(mock_repo.feeds) == 1


@pytest.mark.asyncio
async def test_log_requires_a_direct_device_post(
    client: httpx.AsyncClient, mock_repo: MockFeedRepository, mock_http: MockHttpClient
) -> None:
    with patch.object(app_module.secret, "ENDPOINT", "http://192.0.2.1/"):
        assert (await client.post("/log")).status_code == 403
        assert (
            await client.post("/log", headers={"X-Forwarded-For": "192.0.2.1"})
        ).status_code == 403
    with patch.object(app_module.secret, "ENDPOINT", "http://127.0.0.1/"):
        assert (await client.get("/log")).status_code == 405
        for name in (
            "Forwarded",
            "X-Forwarded-For",
            "X-Real-IP",
            "X-Forwarded-Proto",
            "Origin",
        ):
            assert (
                await client.post("/log", headers={name: "127.0.0.1"})
            ).status_code == 403
    assert mock_repo.feeds == []
    assert mock_http.calls == []


@freeze_time(FROZEN_TIME, real_asyncio=True)
@pytest.mark.asyncio
async def test_times_returns_feeds_newest_first(
    client: httpx.AsyncClient,
    mock_repo: MockFeedRepository,
) -> None:
    mock_repo.feeds = ["2024-02-01T00:00:00+00:00", "2024-02-10T00:00:00+00:00"]

    response = await client.get("/times")

    assert response.status_code == HTTPStatus.OK
    data = response.json()
    assert data["feed_times"] == [
        "2024-02-10T00:00:00+00:00",
        "2024-02-01T00:00:00+00:00",
    ]


@freeze_time(FROZEN_TIME, real_asyncio=True)
@pytest.mark.asyncio
async def test_times_excludes_feeds_older_than_one_month(
    client: httpx.AsyncClient,
    mock_repo: MockFeedRepository,
) -> None:
    mock_repo.feeds = ["2024-01-01T00:00:00+00:00", "2024-02-01T00:00:00+00:00"]

    response = await client.get("/times")

    assert response.status_code == HTTPStatus.OK
    assert response.json()["feed_times"] == ["2024-02-01T00:00:00+00:00"]


@freeze_time(FROZEN_TIME, real_asyncio=True)
@pytest.mark.asyncio
async def test_times_returns_empty_list_when_no_feeds(
    client: httpx.AsyncClient,
    mock_repo: MockFeedRepository,
) -> None:
    response = await client.get("/times")

    assert response.status_code == HTTPStatus.OK
    assert response.json()["feed_times"] == []


@pytest.mark.asyncio
async def test_main_returns_html() -> None:
    response = await app_module.main()

    assert response.media_type == "text/html"
