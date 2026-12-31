from pathlib import Path

import pytest

from catfeeder.database import SqliteFeedRepository


@pytest.mark.asyncio
async def test_retention_is_opt_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = str(tmp_path / "history.db")
    monkeypatch.delenv("FEED_RETENTION_DAYS", raising=False)
    repo = SqliteFeedRepository(path)
    await repo.create_table()
    old = "2025-12-31T23:59:59+00:00"
    boundary = "2026-01-01T00:00:00+00:00"
    recent = "2026-01-31T00:00:00+00:00"
    for time in (old, boundary, recent):
        await repo.insert(time)
    assert await repo.get_since("") == [recent, boundary, old]

    monkeypatch.setenv("FEED_RETENTION_DAYS", "29")
    with pytest.raises(ValueError):
        SqliteFeedRepository(path)
    monkeypatch.setenv("FEED_RETENTION_DAYS", "30")
    repo = SqliteFeedRepository(path)
    await repo.insert(recent)
    assert await repo.get_since("") == [recent, recent, boundary]
