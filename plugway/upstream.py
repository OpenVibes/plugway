"""The connections from Plugway to the apps.

One session per (Plugway key, app) is kept and used again, because some servers remember things per session. A session
that has been quiet for ten minutes is closed. If an app says it doesn't know a session any more (it was restarted), the
session is opened again and the call repeated once, which is safe because the app refused it unread. Any other failure is
reported, never repeated.

For a command (stdio) a session is a process. `spare` is one that was started without a key (while waking, or to read
its tools); the first key that calls takes it over. The last process of an app is left to PowerControl to stop."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .db import jload
from .secret import Vault
from .stdio import START_S, StdioLink, Tray
from .tasks import Tasks
from .wire import AppError, HttpLink, Link, Stale, http_client

QUIET_S = 600.0


@dataclass
class Slot:
    link: Link | None = None
    opening: asyncio.Lock = field(default_factory=asyncio.Lock)
    busy: int = 0
    used_at: float = 0.0
    dropped: bool = False


class Upstream:
    def __init__(self, vault: Vault, tray: Tray, clock: Callable[[], float] = time.time, http: Any = None) -> None:
        self.vault, self.tray, self.clock = vault, tray, clock
        self.http = http or http_client()
        self.tasks = Tasks()
        self.slots: dict[tuple[int, int | None], Slot] = {}
        self.on_stdio_exit: Callable[[int], None] = lambda app_id: None     # the last process of an app has ended

    # ---------------------------------------------------------------- opening

    def headers(self, app: dict[str, Any]) -> dict[str, str]:
        key = self.vault.open(app["secret"])
        if not key or app["auth"] == "none":
            return {}
        return {app["header_name"]: key} if app["auth"] == "header" else {"Authorization": f"Bearer {key}"}

    async def open(self, app: dict[str, Any], timeout: float | None = None) -> Link:
        """A new connection that has shaken hands. The caller closes it."""
        link: Link
        if app["transport"] == "stdio":
            pipe = await self.tray.open(app["command"], jload(app["args"], []), self.vault.open_json(app["env"]))
            link = StdioLink(pipe, self.tasks, lambda _: self._stdio_ended(app["id"]))
        else:
            link = HttpLink(self.http, app["url"], self.headers(app), self.tasks)
        try:
            await link.handshake(timeout or (START_S if app["transport"] == "stdio" else 20.0))
        except BaseException:
            self.tasks.spawn(link.close())
            raise
        return link

    async def read(self, app: dict[str, Any], link: Link | None = None) -> dict[str, Any]:
        """What an app says about itself: {server, guide, tools}. Without a link it connects just for this."""
        own = link is None
        link = link or await self.open(app)
        try:
            server = link.info.get("serverInfo") or {}
            return {"server": str(server.get("name") or "")[:80], "version": str(server.get("version") or "")[:40],
                    "guide": str(link.info.get("instructions") or ""), "tools": await link.tools()}
        finally:
            if own:
                self.tasks.spawn(link.close())

    # ---------------------------------------------------------------- calls

    async def session(self, app: dict[str, Any], key_id: int | None) -> tuple[Slot, Link]:
        where = (app["id"], key_id)
        slot = self.slots.get(where) or Slot()
        self.slots[where] = slot
        slot.used_at = self.clock()
        if slot.link and slot.link.alive:
            return slot, slot.link
        async with slot.opening:
            if not (slot.link and slot.link.alive):
                spare = self.slots.pop((app["id"], None), None) if key_id is not None and app["transport"] == "stdio" else None
                if spare and spare.link and spare.link.alive and not spare.busy:
                    slot.link = spare.link
                else:
                    slot.link = None
                    slot.link = await self.open(app)
            if slot.dropped:                    # the app or the key was closed while this was opening
                self.tasks.spawn(slot.link.close())
                raise AppError("The connection was closed while it was opening. Try again.")
            return slot, slot.link

    async def call(self, app: dict[str, Any], key_id: int | None, tool: str, args: dict[str, Any], timeout: float,
                   sending: Callable[[], None] = lambda: None) -> dict[str, Any]:
        """Runs one tool and returns the app's result as it came. `sending` is called right before the first attempt."""
        for attempt in (1, 2):
            slot, link = await self.session(app, key_id)
            if attempt == 1:
                sending()
            slot.busy += 1
            try:
                return await link.request("tools/call", {"name": tool, "arguments": args}, timeout)
            except Stale:
                if slot.link is link:           # a parallel call may have opened a new one already
                    slot.link = None
                if attempt == 2:
                    raise
            finally:
                slot.busy -= 1
                slot.used_at = self.clock()
        raise AssertionError("unreachable")

    # ---------------------------------------------------------------- closing

    def running(self, app_id: int) -> bool:
        return any(a == app_id and s.link and s.link.alive for (a, _), s in self.slots.items())

    def _stdio_ended(self, app_id: int) -> None:
        if not self.running(app_id):
            self.on_stdio_exit(app_id)

    async def _drop(self, which: list[tuple[int, int | None]]) -> None:
        links = []
        for where in which:
            slot = self.slots.pop(where, None)
            if slot:
                slot.dropped = True
                if slot.link:
                    links.append(slot.link)
        await asyncio.gather(*(x.close() for x in links))

    async def close_app(self, app_id: int) -> None:
        await self._drop([w for w in self.slots if w[0] == app_id])

    async def close_key(self, key_id: int) -> None:
        await self._drop([w for w in self.slots if w[1] == key_id])

    async def close_quiet(self) -> None:
        """Closes sessions nobody used for ten minutes, except the last process of a command."""
        t = self.clock()
        quiet = []
        for (app_id, key_id), slot in self.slots.items():
            if slot.busy or slot.opening.locked() or t - slot.used_at < QUIET_S:
                continue
            others = any(a == app_id and s is not slot and s.link and s.link.alive and (a, k) not in quiet
                         for (a, k), s in self.slots.items())
            if not isinstance(slot.link, StdioLink) or not slot.link.alive or others:
                quiet.append((app_id, key_id))
        await self._drop(quiet)

    async def close(self) -> None:
        await self._drop(list(self.slots))
        await self.tasks.close(grace=3)
        await self.http.aclose()
