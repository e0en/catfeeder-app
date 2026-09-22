from http import HTTPStatus

import aiohttp
import httpx
import pytest
from freezegun import freeze_time

from catfeeder import app as app_module
from tests.conftest import MockFeedRepository, MockHttpClient

FROZEN_TIME = "2024-02-15T12:00:00+00:00"


@pytest.mark.asyncio
async def test_feed_success_logs_time(
    client: httpx.AsyncClient,
    mock_http: MockHttpClient,
    mock_repo: MockFeedRepository,
) -> None:
    response = await client.get("/feed")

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

    response = await client.get("/feed")

    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert len(mock_repo.feeds) == 0


@pytest.mark.asyncio
async def test_feed_connection_failure_does_not_log(
    client: httpx.AsyncClient,
    mock_http: MockHttpClient,
    mock_repo: MockFeedRepository,
) -> None:
    mock_http.error = aiohttp.ClientConnectorError(None, OSError("connection refused"))

    response = await client.get("/feed")

    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert "전원과 네트워크 연결" in response.json()["detail"]
    assert mock_repo.feeds == []


@pytest.mark.asyncio
async def test_feed_timeout_does_not_log(
    client: httpx.AsyncClient,
    mock_http: MockHttpClient,
    mock_repo: MockFeedRepository,
) -> None:
    mock_http.error = TimeoutError()

    response = await client.get("/feed")

    assert response.status_code == HTTPStatus.GATEWAY_TIMEOUT
    assert "응답 시간이 초과" in response.json()["detail"]
    assert mock_repo.feeds == []


@pytest.mark.asyncio
async def test_feed_device_http_error_does_not_log(
    client: httpx.AsyncClient,
    mock_http: MockHttpClient,
    mock_repo: MockFeedRepository,
) -> None:
    mock_http.status = HTTPStatus.BAD_GATEWAY

    response = await client.get("/feed")

    assert response.status_code == HTTPStatus.BAD_GATEWAY
    assert "HTTP 502" in response.json()["detail"]
    assert mock_repo.feeds == []


@pytest.mark.asyncio
async def test_log_adds_feed_time(
    client: httpx.AsyncClient,
    mock_repo: MockFeedRepository,
) -> None:
    response = await client.get("/log")

    assert response.status_code == HTTPStatus.OK
    assert len(mock_repo.feeds) == 1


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
