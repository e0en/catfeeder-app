from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from http import HTTPStatus

import aiohttp
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from catfeeder import secret
from catfeeder.database import FeedRepository, feed_repository
from catfeeder.http_client import HttpClient, http_client

STATIC_DIR = "static"
STATIC_ROUTE = "/static"
INDEX_HTML = "static/index.html"


_http_client: HttpClient = http_client
_feed_repo: FeedRepository = feed_repository


def set_dependencies(
    http: HttpClient | None = None,
    repo: FeedRepository | None = None,
) -> None:
    global _http_client, _feed_repo
    if http is not None:
        _http_client = http
    if repo is not None:
        _feed_repo = repo


@asynccontextmanager
async def lifespan(_: FastAPI):
    await _feed_repo.create_table()
    yield


app = FastAPI(lifespan=lifespan)
app.mount(STATIC_ROUTE, StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/feed")
async def feed():
    try:
        status = await _http_client.get(secret.ENDPOINT)
    except TimeoutError as error:
        raise HTTPException(
            status_code=HTTPStatus.GATEWAY_TIMEOUT,
            detail="급식기 응답 지연",
        ) from error
    except aiohttp.ClientConnectionError as error:
        raise HTTPException(
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            detail="급식기 연결 실패",
        ) from error

    if status == HTTPStatus.OK:
        await write_log()
        return {}
    detail = {
        HTTPStatus.CONFLICT: "이미 급식 중",
        HTTPStatus.SERVICE_UNAVAILABLE: "급식기 작동 불가",
    }.get(status, f"급식 실패 (HTTP {status})")
    raise HTTPException(status_code=status, detail=detail)


@app.get("/log")
async def add_log():
    await write_log()
    return {}


async def write_log():
    now = datetime.now(tz=UTC).isoformat()
    await _feed_repo.insert(now)


DAYS_IN_MONTH = 30


@app.get("/times")
async def get_times():
    cutoff = datetime.now(tz=UTC) - timedelta(days=DAYS_IN_MONTH)
    times = await _feed_repo.get_since(cutoff.isoformat())
    return {"feed_times": times}


@app.get("/")
async def main():
    return FileResponse(INDEX_HTML)
