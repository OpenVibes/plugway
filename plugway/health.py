"""Is every app that should be on really there? An MCP handshake every minute; two misses in a row make it `down`."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from .apps import Apps, server_mark, told
from .control import PowerControl
from .stdio import StdioLink
from .tasks import Tasks
from .upstream import Upstream
from .wire import Answered, AppError

EVERY_S = 60.0
LIMIT_S = 5.0
MISSES = 2
REREAD_S = 6 * 3600.0           # tool lists are read again this often even when nothing seems to have changed
log = logging.getLogger("plugway")


class Health:
    def __init__(self, apps: Apps, upstream: Upstream, control: PowerControl) -> None:
        self.apps, self.upstream, self.control = apps, upstream, control
        self.misses: dict[int, int] = {}
        self.tasks = Tasks()

    async def loop(self) -> None:
        while True:
            await self.check_all()
            await asyncio.sleep(EVERY_S)

    async def check_all(self) -> None:
        due = [a for a in self.apps.connected() if self.control.state(a) in ("on", "down")]
        for r in await asyncio.gather(*(self.check(a) for a in due), return_exceptions=True):
            if isinstance(r, Exception):
                log.error("A health check failed", exc_info=r)

    def suspect(self, app: dict[str, Any]) -> None:
        """A call found nobody there: count it as a miss and look right away."""
        self.misses[app["id"]] = max(self.misses.get(app["id"], 0), MISSES - 1)
        self.tasks.spawn(self.check(app))

    async def check(self, app: dict[str, Any]) -> bool:
        app_id = app["id"]
        try:
            ms, mark, ended = await self._knock(app)
        except (AppError, TimeoutError) as e:
            if self._still_wanted(app):
                n = self.misses[app_id] = self.misses.get(app_id, 0) + 1
                if n >= MISSES:
                    why = told(app, e.detail) if isinstance(e, AppError) else f"{app['name']} doesn't answer."
                    self.apps.set_state(app_id, "down", why)
            return False
        self.misses.pop(app_id, None)
        if not self._still_wanted(app) or ended:
            return True
        back = self.control.state(app) == "down"
        self.apps.save(app_id, quiet=True, latency_ms=ms)
        if back:                    # an app that is on may carry a message, such as why it couldn't be stopped
            self.apps.set_state(app_id, "on")
        if back or mark != app["server"] or self.apps.clock() - (app["refreshed_at"] or 0) > REREAD_S:
            await self._reread(app)
        return True

    def _still_wanted(self, app: dict[str, Any]) -> bool:
        """Between asking and hearing back somebody may have switched it off, removed it or changed its address."""
        return self.apps.find(app["id"]) is app and self.control.state(app) in ("on", "down")

    async def _knock(self, app: dict[str, Any]) -> tuple[int, str, bool]:
        started = time.monotonic()
        link = next((s.link for (a, _), s in self.upstream.slots.items()
                     if a == app["id"] and isinstance(s.link, StdioLink) and s.link.alive), None)
        if link:
            try:
                await link.request("ping", timeout=LIMIT_S)
            except Answered:
                pass                        # it doesn't know ping, but it is there
            return int((time.monotonic() - started) * 1000), app["server"], False
        if app["transport"] == "stdio":
            # a command that should run but doesn't: starting it is the check, and `wake` sets the state itself
            self.control.wake_soon(app)
            return 0, app["server"], True
        async with asyncio.timeout(LIMIT_S):
            link = await self.upstream.open(app, LIMIT_S)
        ms = int((time.monotonic() - started) * 1000)
        self.tasks.spawn(link.close())
        server = link.info.get("serverInfo") or {}
        return ms, server_mark({"server": str(server.get("name") or "")[:80], "version": str(server.get("version") or "")[:40],
                                "guide": str(link.info.get("instructions") or "")}), False

    async def _reread(self, app: dict[str, Any]) -> None:
        try:
            reading = await self.upstream.read(app)
        except AppError:
            return
        if self.apps.find(app["id"]) is app:
            self.apps.store_reading(app["id"], reading)

    async def close(self) -> None:
        await self.tasks.close()
