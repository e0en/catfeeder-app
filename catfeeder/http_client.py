from typing import Protocol

import aiohttp


# Five seconds keeps the control responsive while allowing a local Wi-Fi device
# enough time to accept and answer a simple command.
REQUEST_TIMEOUT_SECONDS = 5
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_SECONDS)


class HttpClient(Protocol):
    async def get(self, url: str) -> int:
        """Perform GET request and return status code."""
        ...


class AiohttpClient:
    async def get(self, url: str) -> int:
        async with aiohttp.request("GET", url, timeout=REQUEST_TIMEOUT) as response:
            return response.status


http_client: HttpClient = AiohttpClient()
