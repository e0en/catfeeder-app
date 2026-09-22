import asyncio
from unittest.mock import patch

from catfeeder.http_client import (
    AiohttpClient,
    REQUEST_TIMEOUT,
    REQUEST_TIMEOUT_SECONDS,
)


class MockResponse:
    status = 200

    async def __aenter__(self) -> "MockResponse":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


def test_aiohttp_client_uses_finite_timeout() -> None:
    with patch(
        "catfeeder.http_client.aiohttp.request", return_value=MockResponse()
    ) as request:
        status = asyncio.run(AiohttpClient().get("http://test-device.invalid/feed"))

    assert status == 200
    assert REQUEST_TIMEOUT.total == REQUEST_TIMEOUT_SECONDS == 5
    assert request.call_args.kwargs["timeout"] is REQUEST_TIMEOUT
