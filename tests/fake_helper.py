"""A power helper that switches the fake apps on and off, and misbehaves when a test asks it to."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from pathlib import Path
from typing import Any

from fake_mcp import FakeApp, Fakes


async def until(true: Any, seconds: float = 4) -> None:
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "waited in vain"
        await asyncio.sleep(0.005)


class FakeHelper:
    """`compose:<name>` is the server of the fake app with that name."""

    def __init__(self, fakes: Fakes, path: Path) -> None:
        self.fakes, self.path = fakes, path
        self.log: list[str] = []                    # "start notes", "stop notes"
        self.starts_in = self.stops_in = 0.0        # seconds docker needs
        self.answers_in = 0.0                       # seconds more until the app itself answers
        self.refuse: dict[str, str] = {}            # "start" → the error it gives
        self.dies_starting: set[str] = set()        # these end again at once
        self.running: set[str] = set()
        self.server: asyncio.Server | None = None
        self.open: set[asyncio.StreamWriter] = set()
        self.later: set[asyncio.Task[None]] = set()

    async def listen(self) -> "FakeHelper":
        self.path.unlink(missing_ok=True)
        self.server = await asyncio.start_unix_server(self._serve, str(self.path))
        return self

    async def gone(self) -> None:
        """As when its process is killed: open requests break off, and the socket's file stays."""
        if self.server:
            self.server.close()
            for writer in list(self.open):
                writer.transport.abort()
            self.server = None
            await asyncio.sleep(0)

    def set(self, app: FakeApp, on: bool) -> None:
        """Somebody uses docker by hand."""
        (self.running.add if on else self.running.discard)(app.name)
        app.up = on
        if not on:
            app.sessions.clear()

    def count(self, what: str) -> int:
        return self.log.count(what)

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.open.add(writer)
        with contextlib.suppress(OSError):
            while line := await reader.readline():
                writer.write(json.dumps(await self._do(json.loads(line))).encode() + b"\n")
                await writer.drain()
        self.open.discard(writer)
        writer.close()

    def _state(self, name: str) -> str:
        return "running" if name in self.running else "stopped"

    async def _do(self, asked: dict[str, Any]) -> dict[str, Any]:
        op = asked["op"]
        if op == "list":
            return {"ok": True, "units": [{"id": f"compose:{n}", "name": n.title(), "kind": "compose", "state": self._state(n)} for n in self.fakes.apps]}
        name = asked["unit"].removeprefix("compose:")
        if name not in self.fakes.apps:
            return {"ok": False, "error": "No such unit"}
        if op in ("start", "stop"):
            self.log.append(f"{op} {name}")
            if op in self.refuse:
                return {"ok": False, "error": self.refuse[op]}
            await asyncio.sleep(self.starts_in if op == "start" else self.stops_in)
            if op == "stop":
                self.set(self.fakes.apps[name], False)
            elif name not in self.dies_starting and name not in self.running:
                self.running.add(name)
                task = asyncio.create_task(self._answer_soon(name))
                self.later.add(task)
                task.add_done_callback(self.later.discard)
        return {"ok": True, "state": self._state(name)}

    async def _answer_soon(self, name: str) -> None:
        if self.answers_in:
            await asyncio.sleep(self.answers_in)
        if name in self.running:
            self.fakes.apps[name].up = True
