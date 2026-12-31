import asyncio
from uuid import uuid4

import aiohttp
import pytest

from catfeeder.http_client import REQUEST_TIMEOUT, AiohttpClient


@pytest.mark.asyncio
@pytest.mark.parametrize("redirect", [False, True])
async def test_no_second_command_after_disconnect_or_redirect(redirect: bool) -> None:
    requests = []
    key = str(uuid4())

    async def device(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        requests.append(await reader.readuntil(b"\r\n\r\n"))
        if redirect:
            writer.write(
                b"HTTP/1.1 307 Temporary Redirect\r\nLocation: /feed\r\nContent-Length: 0\r\n\r\n"
            )
            await writer.drain()
        writer.close()
        await writer.wait_closed()

    async with await asyncio.start_server(device, "127.0.0.1", 0) as server:
        url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/feed"
        client = AiohttpClient()
        if redirect:
            assert await client.post_feed(url, key) == 307
        else:
            with pytest.raises(aiohttp.ServerDisconnectedError):
                await client.post_feed(url, key)

    assert REQUEST_TIMEOUT.total == 5
    assert len(requests) == 1
    assert requests[0].startswith(b"POST /feed HTTP/1.1\r\n")
    assert f"Idempotency-Key: {key}\r\n".encode() in requests[0]
