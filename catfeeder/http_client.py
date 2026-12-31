from typing import Protocol

import aiohttp

# Five seconds keeps the control responsive while allowing a local Wi-Fi device
# enough time to accept and answer a simple command.
REQUEST_TIMEOUT_SECONDS = 5
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_SECONDS)


class HttpClient(Protocol):
    async def post_feed(self, url: str, key: str) -> int:
        """Send one keyed feed command without following redirects."""
        ...


class AiohttpClient:
    async def post_feed(self, url: str, key: str) -> int:
        async with aiohttp.request(
            "POST",
            url,
            headers={"Idempotency-Key": key},
            allow_redirects=False,
            timeout=REQUEST_TIMEOUT,
        ) as response:
            return response.status


http_client: HttpClient = AiohttpClient()
