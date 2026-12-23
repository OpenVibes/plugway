"""Live events for the web and phone apps (Server-Sent Events). Safe to publish from any thread."""

from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator, Callable

from .db import jdump

PING_EVERY = 20.0
Event = tuple[str, dict[str, Any]]


class Bus:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subs: set[asyncio.Queue[Event | None]] = set()

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def publish(self, name: str, data: dict[str, Any] | None = None) -> None:
        if self._subs and self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._deliver, (name, data or {}))

    def _deliver(self, event: Event | None) -> None:
        for q in list(self._subs):
            if q.full():                    # a reader that stopped reading: drop it, it reconnects and refetches
                while not q.empty():
                    q.get_nowait()
                q.put_nowait(None)
                self._subs.discard(q)
            else:
                q.put_nowait(event)

    def close(self) -> None:
        self._deliver(None)

    async def stream(self, alive: Callable[[], bool], shape: Callable[[str, dict[str, Any]], dict[str, Any]]) -> AsyncIterator[str]:
        """SSE text for one reader, until it leaves or its session or key ends (`alive`). `shape` fits an event to the reader."""
        q: asyncio.Queue[Event | None] = asyncio.Queue(maxsize=500)
        self._subs.add(q)
        try:
            yield ": connected\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), PING_EVERY)
                except TimeoutError:
                    event = ("", {})
                if event is None or not alive():
                    return
                name, data = event
                yield f"event: {name}\ndata: {jdump(shape(name, data))}\n\n" if name else ": ping\n\n"
        finally:
            self._subs.discard(q)
