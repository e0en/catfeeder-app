import asyncio
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from urllib.parse import urljoin, urlsplit
from uuid import UUID

import aiohttp
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from catfeeder import secret
from catfeeder.database import HISTORY_DAYS, FeedRepository, feed_repository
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


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)
app.mount(STATIC_ROUTE, StaticFiles(directory=STATIC_DIR), name="static")


@app.middleware("http")
async def browser_headers(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if not request.scope["path"].startswith(f"{STATIC_ROUTE}/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def valid_feed_origin(request: Request) -> bool:
    origins = request.headers.getlist("origin")
    host = request.headers.get("host", "")
    if host == "puppet.2501.dev":
        return origins == ["https://puppet.2501.dev"]
    # A local browser or the timer can call Uvicorn directly, never via nginx.
    return (
        is_direct_request(request, "127.0.0.1")
        and host.partition(":")[0] in {"localhost", "127.0.0.1"}
        and origins == [f"http://{host}"]
    )


# One device and one Uvicorn worker. Never queue a second feed behind a slow one.
_feeding = asyncio.Lock()
_logged: OrderedDict[UUID, str] = OrderedDict()


@app.post("/feed")
async def feed(request: Request):
    if not valid_feed_origin(request):
        raise HTTPException(HTTPStatus.FORBIDDEN, "허용되지 않은 요청")
    keys = request.headers.getlist("idempotency-key")
    try:
        key = UUID(keys[0]) if len(keys) == 1 else None
    except ValueError:
        key = None
    if key is None or key.version != 4 or str(key) != keys[0].lower():
        raise HTTPException(HTTPStatus.BAD_REQUEST, "잘못된 요청 ID")

    if key in _logged:
        return {"feed_time": _logged[key]}
    if _feeding.locked():
        raise HTTPException(HTTPStatus.CONFLICT, "이미 급식 중")
    async with _feeding:
        await send_feed(str(key))
        feed_time = await write_log()
        _logged[key] = feed_time
        if len(_logged) > 16:
            _logged.popitem(last=False)
    return {"feed_time": feed_time}


async def send_feed(key: str) -> None:
    try:
        status = await _http_client.post_feed(urljoin(secret.ENDPOINT, "/feed"), key)
    except aiohttp.ClientConnectorError as error:
        raise HTTPException(
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            detail="급식기 연결 실패",
        ) from error
    except (TimeoutError, aiohttp.ClientError) as error:
        raise HTTPException(
            status_code=HTTPStatus.GATEWAY_TIMEOUT,
            detail="급식 여부 미확인",
        ) from error

    if status == HTTPStatus.OK:
        return
    if status < 400:
        raise HTTPException(HTTPStatus.BAD_GATEWAY, "급식 여부 미확인")
    detail = {
        HTTPStatus.CONFLICT: "이미 급식 중",
        HTTPStatus.SERVICE_UNAVAILABLE: "급식기 작동 불가",
    }.get(status, f"급식 실패 (HTTP {status})")
    raise HTTPException(status_code=status, detail=detail)


def is_direct_request(request: Request, host: str | None) -> bool:
    # Uvicorn must keep the socket peer (--no-proxy-headers).
    return (
        request.client is not None
        and request.client.host == host
        and not any(
            name in request.headers
            for name in (
                "forwarded",
                "x-forwarded-for",
                "x-real-ip",
                "x-forwarded-proto",
            )
        )
    )


@app.post("/log", include_in_schema=False)
async def add_log(request: Request):
    if (
        not is_direct_request(request, urlsplit(secret.ENDPOINT).hostname)
        or "origin" in request.headers
    ):
        raise HTTPException(HTTPStatus.FORBIDDEN)
    await write_log()
    return {}


async def write_log() -> str:
    now = datetime.now(tz=UTC).isoformat()
    await _feed_repo.insert(now)
    return now


@app.get("/times")
async def get_times():
    cutoff = datetime.now(tz=UTC) - timedelta(days=HISTORY_DAYS)
    times = await _feed_repo.get_since(cutoff.isoformat())
    return {"feed_times": times}


@app.get("/")
async def main():
    return FileResponse(INDEX_HTML)
