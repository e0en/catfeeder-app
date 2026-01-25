from typing import Protocol

import aiohttp


class HttpClient(Protocol):
    async def get(self, url: str) -> int:
        """Perform GET request and return status code."""
        ...


class AiohttpClient:
    async def get(self, url: str) -> int:
        async with aiohttp.request("GET", url) as response:
            return response.status


http_client: HttpClient = AiohttpClient()
