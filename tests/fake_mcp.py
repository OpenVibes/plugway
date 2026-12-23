"""Little MCP servers for the tests, spoken by hand so they can misbehave on purpose: forget sessions, hang, die in the
middle of a call. All of them live behind one unix socket, so no test opens a network port."""

from __future__ import annotations

import asyncio
import contextlib
import json
import tempfile
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx
import uvicorn

Handler = Callable[[dict[str, Any]], Any]


def tool(name: str, description: str = "", props: dict[str, Any] | None = None, required: list[str] | None = None, **hints: bool) -> dict[str, Any]:
    return {"name": name, "description": description or f"Does {name}.",
            "inputSchema": {"type": "object", "properties": props or {}, "required": required or []}, **({"annotations": hints} if hints else {})}


NOTES = [
    tool("search_notes", "Search the user's notes.", {"query": {"type": "string"}, "limit": {"type": "integer"}}, ["query"], readOnlyHint=True),
    tool("read_note", "Read one note.", {"id": {"type": "string"}}, ["id"], readOnlyHint=True),
    tool("write_note", "Write a note.", {"id": {"type": "string"}, "text": {"type": "string"}, "password": {"type": "string"}}, ["id"]),
    tool("delete_note", "Delete a note for good.", {"id": {"type": "string"}}, ["id"], destructiveHint=True),
]


class FakeApp:
    def __init__(self, name: str, tools: list[dict[str, Any]], key: str = "", guide: str = "") -> None:
        self.name, self.tools, self.key, self.guide = name, tools, key, guide
        self.up = True
        self.sse = False
        self.sessions: set[str] = set()
        self.opened = 0
        self.calls: list[tuple[str, dict[str, Any], str]] = []       # (tool, arguments, session)
        self.cancelled = 0
        self.closed: list[str] = []
        self.answers: dict[str, Handler] = {}
        self.finished = asyncio.Event()

    @property
    def url(self) -> str:
        return f"http://fake/{self.name}/mcp"

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        async def answer(status: int, body: Any = None, headers: dict[str, str] | None = None, kind: str = "application/json") -> None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else b""
            await send({"type": "http.response.start", "status": status,
                        "headers": [(b"content-type", kind.encode()), *((k.encode(), v.encode()) for k, v in (headers or {}).items())]})
            await send({"type": "http.response.body", "body": data})

        h = {k.decode(): v.decode() for k, v in scope["headers"]}
        if not self.up:
            return await answer(503, {"detail": "stopped"})
        if self.key and h.get("authorization") != f"Bearer {self.key}":
            return await answer(401, {"detail": "no"})
        session = h.get("mcp-session-id", "")
        if scope["method"] == "DELETE":
            self.closed.append(session)
            self.sessions.discard(session)
            return await answer(200)
        body = b""
        more = True
        while more:
            m = await receive()
            body, more = body + m.get("body", b""), m.get("more_body", False)
        msg = json.loads(body)
        method, params = msg["method"], msg.get("params") or {}
        if method == "initialize":
            sid = uuid.uuid4().hex
            self.sessions.add(sid)
            self.opened += 1
            return await answer(200, self._ok(msg, {"protocolVersion": params["protocolVersion"], "capabilities": {"tools": {}},
                                                    "serverInfo": {"name": self.name, "version": "1"}, "instructions": self.guide}),
                                {"mcp-session-id": sid})
        if session not in self.sessions:
            return await answer(404, {"detail": "Session not found"})
        if method == "notifications/cancelled":
            self.cancelled += 1
        if "id" not in msg:
            return await answer(202)
        if method == "tools/list":
            return await answer(200, self._ok(msg, {"tools": self.tools}))
        if method != "tools/call":
            return await answer(200, self._ok(msg, {}))
        self.calls.append((params["name"], params["arguments"], session))
        result = self.answers.get(params["name"], lambda a: f"{params['name']} ran")(params["arguments"])
        if isinstance(result, Awaitable):
            result = await result
        if result is DIE:
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json"), (b"content-length", b"500")]})
            await send({"type": "http.response.body", "body": b'{"jsonrpc"', "more_body": True})
            raise ConnectionResetError
        if isinstance(result, str):
            result = {"content": [{"type": "text", "text": result}]}
        self.finished.set()
        ok = msg_error(msg, result) if "code" in result else self._ok(msg, result)
        if self.sse:
            ping = {"jsonrpc": "2.0", "method": "notifications/message", "params": {"level": "info", "data": "hm"}}
            text = "".join(f"event: message\ndata: {json.dumps(m)}\n\n" for m in (ping, ok))
            return await answer(200, text.encode(), kind="text/event-stream")
        await answer(200, ok)

    @staticmethod
    def _ok(msg: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg["id"], "result": result}


DIE = object()


def msg_error(msg: dict[str, Any], error: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg["id"], "error": error}


class SocketServer(uvicorn.Server):
    """uvicorn on a unix socket inside the test's own event loop."""

    def __init__(self, app: Any, path: Path) -> None:
        super().__init__(uvicorn.Config(app, uds=str(path), log_level="critical", lifespan="off", timeout_graceful_shutdown=0))
        self.path = path

    async def __aenter__(self) -> "SocketServer":
        self._task = asyncio.create_task(self._serve())
        while not self.started:
            await asyncio.sleep(0.005)
        return self

    async def __aexit__(self, *_: Any) -> None:
        self.should_exit = True
        with contextlib.suppress(asyncio.CancelledError):
            await self._task

    def client(self, **k: Any) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(uds=str(self.path)), timeout=30, **k)


class Fakes:
    """All fake apps of one test, by name."""

    def __init__(self) -> None:
        self.apps: dict[str, FakeApp] = {}

    def add(self, name: str = "notes", tools: list[dict[str, Any]] | None = None, **k: Any) -> FakeApp:
        self.apps[name] = FakeApp(name, NOTES if tools is None else tools, **k)
        return self.apps[name]

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        with contextlib.suppress(ConnectionResetError):
            await self.apps[scope["path"].split("/")[1]](scope, receive, send)


def short_dir() -> tempfile.TemporaryDirectory[str]:
    """A unix socket's path must be under about 100 characters, which the system's own folder for temporary files isn't always."""
    return tempfile.TemporaryDirectory(prefix="pw-", dir="/tmp")
