from http import HTTPStatus

from fastapi.testclient import TestClient
from freezegun import freeze_time

from tests.conftest import MockFeedRepository, MockHttpClient

FROZEN_TIME = "2024-02-15T12:00:00+00:00"


def test_feed_success_logs_time(
    client: TestClient,
    mock_http: MockHttpClient,
    mock_repo: MockFeedRepository,
) -> None:
    response = client.get("/feed")

    assert response.status_code == HTTPStatus.OK
    assert len(mock_http.calls) == 1
    assert len(mock_repo.feeds) == 1


def test_feed_failure_returns_error(
    client: TestClient,
    mock_http: MockHttpClient,
    mock_repo: MockFeedRepository,
) -> None:
    mock_http.status = HTTPStatus.SERVICE_UNAVAILABLE

    response = client.get("/feed")

    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert len(mock_repo.feeds) == 0


def test_log_adds_feed_time(
    client: TestClient,
    mock_repo: MockFeedRepository,
) -> None:
    response = client.get("/log")

    assert response.status_code == HTTPStatus.OK
    assert len(mock_repo.feeds) == 1


@freeze_time(FROZEN_TIME)
def test_times_returns_feeds_newest_first(
    client: TestClient,
    mock_repo: MockFeedRepository,
) -> None:
    mock_repo.feeds = ["2024-02-01T00:00:00+00:00", "2024-02-10T00:00:00+00:00"]

    response = client.get("/times")

    assert response.status_code == HTTPStatus.OK
    data = response.json()
    assert data["feed_times"] == [
        "2024-02-10T00:00:00+00:00",
        "2024-02-01T00:00:00+00:00",
    ]


@freeze_time(FROZEN_TIME)
def test_times_excludes_feeds_older_than_one_month(
    client: TestClient,
    mock_repo: MockFeedRepository,
) -> None:
    mock_repo.feeds = ["2024-01-01T00:00:00+00:00", "2024-02-01T00:00:00+00:00"]

    response = client.get("/times")

    assert response.status_code == HTTPStatus.OK
    assert response.json()["feed_times"] == ["2024-02-01T00:00:00+00:00"]


@freeze_time(FROZEN_TIME)
def test_times_returns_empty_list_when_no_feeds(
    client: TestClient,
    mock_repo: MockFeedRepository,
) -> None:
    response = client.get("/times")

    assert response.status_code == HTTPStatus.OK
    assert response.json()["feed_times"] == []


def test_main_returns_html(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == HTTPStatus.OK
    assert "text/html" in response.headers["content-type"]
