from collections.abc import AsyncGenerator
from http import HTTPStatus

import httpx
import pytest
import pytest_asyncio

from catfeeder import app as app_module


class MockHttpClient:
    def __init__(self, status: int = HTTPStatus.OK) -> None:
        self.status = status
        self.error: Exception | None = None
        self.calls: list[tuple[str, str]] = []

    async def post_feed(self, url: str, key: str) -> int:
        self.calls.append((url, key))
        if self.error is not None:
            raise self.error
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


@pytest_asyncio.fixture
async def client(
    mock_http: MockHttpClient,
    mock_repo: MockFeedRepository,
) -> AsyncGenerator[httpx.AsyncClient, None]:
    app_module._logged.clear()
    app_module.set_dependencies(http=mock_http, repo=mock_repo)
    transport = httpx.ASGITransport(app=app_module.app)
    async with httpx.AsyncClient(
        transport=transport, base_url="https://puppet.2501.dev"
    ) as c:
        yield c
