"""Runs the demo's MCP servers: eight behind one port, two as commands, and a stand-in for the power helper that really
switches the first eight on and off.

`python -m plugway.demo_host garden` runs one of them over stdio."""

from __future__ import annotations

import asyncio
import contextlib
import json
import sys
from pathlib import Path
from typing import Any, AsyncIterator

from mcp.server.fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount
from starlette.types import ASGIApp, Receive, Scope, Send

from .demo_home import chores, garden, ledger, library, recipes
from .demo_work import photos, postbox, trips, weather, workbench

SERVERS: dict[str, FastMCP] = {"recipes": recipes, "garden": garden, "ledger": ledger, "trips": trips, "library": library, "photos": photos,
                               "chores": chores, "weather": weather, "postbox": postbox, "workbench": workbench}
COMMANDS = ("garden", "weather")            # these run over stdio
WEB = tuple(s for s in SERVERS if s not in COMMANDS)
STARTS_IN = 1.2                             # a pretended start-up time


def demo_key(slug: str) -> str:
    return f"demo_{slug}_0123456789abcdef"


class Host:
    """The eight HTTP servers. One that is switched off answers 503, as a stopped server behind a proxy would."""

    def __init__(self, port: int, starts_in: float = STARTS_IN) -> None:
        self.port, self.starts_in, self.python = port, starts_in, sys.executable
        self.on: set[str] = set(WEB)
        self.turns = {s: asyncio.Lock() for s in WEB}       # like the real helper: one thing at a time per server
        apps = {s: SERVERS[s].streamable_http_app() for s in WEB}

        @contextlib.asynccontextmanager
        async def lifespan(_: Starlette) -> AsyncIterator[None]:
            async with contextlib.AsyncExitStack() as stack:
                for s in WEB:
                    await stack.enter_async_context(SERVERS[s].session_manager.run())
                yield

        self.app = Starlette(routes=[Mount(f"/{s}", app=self._door(s, a)) for s, a in apps.items()], lifespan=lifespan)

    def url(self, slug: str) -> str:
        return f"http://127.0.0.1:{self.port}/{slug}/mcp"

    def _door(self, slug: str, app: ASGIApp) -> ASGIApp:
        async def door(scope: Scope, receive: Receive, send: Send) -> None:
            headers = dict(scope.get("headers") or [])
            no = (503, "switched off") if slug not in self.on else (401, "wrong key") if headers.get(
                b"authorization") != f"Bearer {demo_key(slug)}".encode() else None
            await (JSONResponse({"detail": no[1]}, status_code=no[0]) if no else app)(scope, receive, send)
        return door

    # ---------------------------------------------------------------- the stand-in power helper (CONTRACT §9)

    async def helper(self, path: Path) -> asyncio.Server:
        return await asyncio.start_unix_server(self._serve, str(path))

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(OSError):
            while line := await reader.readline():
                try:
                    asked = json.loads(line)
                    answer = await self._do(asked if isinstance(asked, dict) else {})
                except ValueError:
                    answer = {"ok": False, "error": "That isn't JSON."}
                writer.write(json.dumps(answer).encode() + b"\n")
                await writer.drain()
        writer.close()

    async def _do(self, asked: dict[str, Any]) -> dict[str, Any]:
        state = lambda s: "running" if s in self.on else "stopped"      # noqa: E731
        if asked.get("op") == "list":
            return {"ok": True, "units": [{"id": f"compose:{s}", "name": SERVERS[s].name, "kind": "compose", "state": state(s)} for s in WEB]}
        slug = str(asked.get("unit") or "").removeprefix("compose:")
        if slug not in WEB or asked.get("op") not in ("status", "start", "stop"):
            return {"ok": False, "error": "The power helper doesn't know this unit or this request."}
        if asked["op"] != "status":
            async with self.turns[slug]:
                if asked["op"] == "stop":
                    self.on.discard(slug)
                elif slug not in self.on:
                    await asyncio.sleep(self.starts_in)
                    self.on.add(slug)
        return {"ok": True, "state": state(slug)}


if __name__ == "__main__":
    SERVERS[sys.argv[1]].run()
