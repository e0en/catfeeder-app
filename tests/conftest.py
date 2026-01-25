from http import HTTPStatus
from typing import Generator

import pytest
from fastapi.testclient import TestClient

from catfeeder import app as app_module


class MockHttpClient:
    def __init__(self, status: int = HTTPStatus.OK) -> None:
        self.status = status
        self.calls: list[str] = []

    async def get(self, url: str) -> int:
        self.calls.append(url)
        return self.status


class MockFeedRepository:
    def __init__(self) -> None:
        self.feeds: list[str] = []
        self.table_created = False

    async def create_table(self) -> None:
        self.table_created = True

    async def insert(self, time: str) -> None:
        self.feeds.append(time)

    async def get_since(self, cutoff: str) -> list[str]:
        filtered = [t for t in self.feeds if t >= cutoff]
        return list(reversed(filtered))


@pytest.fixture
def mock_http() -> MockHttpClient:
    return MockHttpClient()


@pytest.fixture
def mock_repo() -> MockFeedRepository:
    return MockFeedRepository()


@pytest.fixture
def client(
    mock_http: MockHttpClient,
    mock_repo: MockFeedRepository,
) -> Generator[TestClient, None, None]:
    app_module.set_dependencies(http=mock_http, repo=mock_repo)
    with TestClient(app_module.app) as c:
        yield c
