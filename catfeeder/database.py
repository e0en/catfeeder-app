import os
from datetime import datetime, timedelta
from typing import Protocol

import aiosqlite

from catfeeder import secret

SQL_CREATE_TABLE = "CREATE TABLE IF NOT EXISTS feeds (time TEXT)"
SQL_INSERT_FEED = "INSERT INTO feeds (time) VALUES (?)"
HISTORY_DAYS = 30
SQL_SELECT_FEEDS_SINCE = "SELECT time FROM feeds WHERE time >= ? ORDER BY time DESC"


class FeedRepository(Protocol):
    async def create_table(self) -> None: ...

    async def insert(self, time: str) -> None: ...

    async def get_since(self, cutoff: str) -> list[str]: ...


class SqliteFeedRepository:
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        days = os.getenv("FEED_RETENTION_DAYS")
        self._retention = timedelta(days=int(days)) if days is not None else None
        if self._retention is not None and self._retention.days < HISTORY_DAYS:
            raise ValueError("FEED_RETENTION_DAYS must cover the full history window")

    async def create_table(self) -> None:
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(SQL_CREATE_TABLE)
            await db.commit()

    async def insert(self, time: str) -> None:
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(SQL_INSERT_FEED, (time,))
            if self._retention is not None:
                cutoff = datetime.fromisoformat(time) - self._retention
                await db.execute(
                    "DELETE FROM feeds WHERE time < ?", (cutoff.isoformat(),)
                )
            await db.commit()

    async def get_since(self, cutoff: str) -> list[str]:
        async with (
            aiosqlite.connect(self._db_path) as db,
            db.execute(SQL_SELECT_FEEDS_SINCE, (cutoff,)) as cursor,
        ):
            rows = await cursor.fetchall()
        return [row[0] for row in rows]


feed_repository: FeedRepository = SqliteFeedRepository(secret.DB_FILE)
