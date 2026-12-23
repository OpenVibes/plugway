"""Background tasks that are kept track of, so none is lost and all of them end when the server does."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Coroutine

log = logging.getLogger("plugway")


class Tasks:
    def __init__(self) -> None:
        self._all: set[asyncio.Task[Any]] = set()

    def __len__(self) -> int:
        return len(self._all)

    def spawn(self, coro: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
        t = asyncio.create_task(coro)
        self._all.add(t)
        t.add_done_callback(self._done)
        return t

    def _done(self, t: asyncio.Task[Any]) -> None:
        self._all.discard(t)
        if not t.cancelled() and t.exception():
            log.error("A background task failed", exc_info=t.exception())

    async def close(self, grace: float = 0.0) -> None:
        """Gives running tasks `grace` seconds, then cancels them."""
        if self._all and grace:
            await asyncio.wait(set(self._all), timeout=grace)
        left = set(self._all)
        for t in left:
            t.cancel()
        await asyncio.gather(*left, return_exceptions=True)
