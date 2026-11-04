from typing import Protocol

import aiosqlite

from catfeeder import secret

SQL_CREATE_TABLE = "CREATE TABLE IF NOT EXISTS feeds (time TEXT)"
SQL_INSERT_FEED = "INSERT INTO feeds (time) VALUES (?)"
SQL_SELECT_FEEDS_SINCE = "SELECT time FROM feeds WHERE time >= ? ORDER BY time DESC"


class FeedRepository(Protocol):
    async def create_table(self) -> None: ...

    async def insert(self, time: str) -> None: ...

    async def get_since(self, cutoff: str) -> list[str]: ...


class SqliteFeedRepository:
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    async def create_table(self) -> None:
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(SQL_CREATE_TABLE)
            await db.commit()

    async def insert(self, time: str) -> None:
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(SQL_INSERT_FEED, (time,))
            await db.commit()

    async def get_since(self, cutoff: str) -> list[str]:
        async with (
            aiosqlite.connect(self._db_path) as db,
            db.execute(SQL_SELECT_FEEDS_SINCE, (cutoff,)) as cursor,
        ):
            rows = await cursor.fetchall()
        return [row[0] for row in rows]


feed_repository: FeedRepository = SqliteFeedRepository(secret.DB_FILE)
