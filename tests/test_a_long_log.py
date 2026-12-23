"""Counting a month of calls takes a while. Nobody else may have to wait for it."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest

from fake_mcp import FakeApp
from harness import Site


@pytest.mark.parametrize("path", ["/usage?days=30", "/calls?q=nothing", "/tools", "/apps/notes", "usage by an agent"])
async def test_counting_holds_nobody_up(site: Site, notes: FakeApp, path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    db = site.core.db
    real = db.x
    slow_ones = 0

    def slow(sql: str, args: Any = ()) -> Any:
        nonlocal slow_ones
        if sql.startswith("SELECT") and " calls " in sql and ("GROUP BY" in sql or "LIKE" in sql) and "app_id=?" not in sql:
            slow_ones += 1
            time.sleep(0.2)             # a long log
        return real(sql, args)

    agent = await site.agent("full")
    await agent.start()
    monkeypatch.setattr(db, "x", slow)
    job = asyncio.create_task(agent.call("plugway.usage") if path[0] != "/" else site("GET", path))
    longest = 0.0
    while not job.done():
        at = time.monotonic()
        await asyncio.sleep(0.002)
        longest = max(longest, time.monotonic() - at)
    assert await job and slow_ones
    assert longest < 0.15
