"""Exercise the packaged runtime with a temporary database and loopback device."""

import asyncio
import os
import socket
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import aiohttp
import uvicorn


async def check(state: Path) -> None:
    sys.path.insert(0, str(Path.cwd()))
    os.environ["STATE_DIRECTORY"] = str(state)
    from catfeeder import secret

    if Path(secret.DB_FILE) != state / "feed_times.db":
        raise RuntimeError("Refusing to use a non-test database")

    calls = []

    async def device(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        calls.append(await reader.readuntil(b"\r\n\r\n"))
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
        )
        await writer.drain()
        writer.close()

    async with await asyncio.start_server(device, "127.0.0.1", 0) as mock:
        endpoint = f"http://127.0.0.1:{mock.sockets[0].getsockname()[1]}/"
        with patch.object(secret, "ENDPOINT", endpoint), socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{sock.getsockname()[1]}"
            config = uvicorn.Config(
                "catfeeder.app:app", log_level="warning", proxy_headers=False
            )
            server = uvicorn.Server(config)
            task = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(10):
                    while not server.started:
                        if task.done():
                            raise RuntimeError("Staged server failed to start")
                        await asyncio.sleep(0.02)
                    async with aiohttp.ClientSession(
                        base_url=url, raise_for_status=True
                    ) as client:
                        async with client.get("/") as page:
                            assert "feedButton" in await page.text()
                        async with client.post(
                            "/log",
                            headers={"X-Forwarded-For": "127.0.0.1"},
                            raise_for_status=False,
                        ) as blocked:
                            assert blocked.status == 403
                        headers = {"Origin": url, "Idempotency-Key": str(uuid4())}
                        for count, route in [
                            (1, "/feed"),
                            (1, "/feed"),
                            (2, "/log"),
                        ]:
                            async with client.post(
                                route,
                                headers=headers if route == "/feed" else None,
                            ) as response:
                                assert response.status == 200
                            async with client.get("/times") as log:
                                assert len((await log.json())["feed_times"]) == count
                        assert len(calls) == 1 and calls[0].startswith(
                            b"POST /feed HTTP/"
                        )
            finally:
                server.should_exit = True
                await task


with TemporaryDirectory() as directory:
    asyncio.run(check(Path(directory)))
print("Web command, button log and history passed with a mock feeder.")
