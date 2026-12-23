"""Apps that are a command instead of an address. The command runs in the tray, a separate container reached over a unix
socket (CONTRACT §9), or as a child process of this server when PLUGWAY_TRAY=inline (tests and `plugway demo`)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from typing import Any, Callable, Protocol

from .foreign import loads
from .tasks import Tasks
from .tray import Server, SpawnError, spawn
from .wire import AppError, Link, Unreachable, reply_to

LINE_LIMIT = 32 << 20
START_S = 60.0              # `npx` may have to download the server first
BACK_S = 3.0                # a tray that restarts is back within this


class Pipe(Protocol):
    """A running command: its output line by line, its input, and a way to end it."""

    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter

    async def close(self) -> str: ...       # → the end of what it wrote to stderr, when known


class Tray(Protocol):
    async def open(self, command: str, args: list[str], env: dict[str, str]) -> Pipe: ...
    async def status(self) -> dict[str, Any]: ...       # {connected, error}


class SocketPipe:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader, self.writer = reader, writer

    async def close(self) -> str:
        self.writer.close()
        with contextlib.suppress(OSError, TimeoutError):
            async with asyncio.timeout(3):
                await self.writer.wait_closed()
        return ""


class SocketTray:
    def __init__(self, path: str) -> None:
        self.path = path

    async def _connect(self, patience: float = 0.0) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """Waits up to `patience` for a tray that isn't there. Nothing has been sent at that point, so nothing can run twice."""
        until = time.monotonic() + patience
        while True:
            try:
                async with asyncio.timeout(5):
                    return await asyncio.open_unix_connection(self.path, limit=LINE_LIMIT)
            except (OSError, TimeoutError) as e:
                if not isinstance(e, (FileNotFoundError, ConnectionRefusedError)) or time.monotonic() >= until:
                    raise Unreachable("The tray that runs commands doesn't answer. Start Plugway's tray container.") from None
            await asyncio.sleep(0.1)

    async def open(self, command: str, args: list[str], env: dict[str, str]) -> Pipe:
        reader, writer = await self._connect(BACK_S)
        try:
            writer.write(json.dumps({"command": command, "args": args, "env": env}).encode() + b"\n")
            async with asyncio.timeout(START_S):
                await writer.drain()
                got = json.loads(await reader.readline() or b"{}")
            if not isinstance(got, dict) or not got.get("ok"):
                raise AppError(f"The command didn't start: {(got or {}).get('error') or 'the tray gave no reason'}")
        except BaseException as e:
            writer.close()
            if isinstance(e, (OSError, TimeoutError, ValueError)):
                raise Unreachable("The tray that runs commands didn't start it.") from None
            raise
        return SocketPipe(reader, writer)

    async def status(self) -> dict[str, Any]:
        try:
            _, writer = await self._connect()
        except AppError as e:
            return {"connected": False, "error": e.detail}
        writer.close()
        return {"connected": True, "error": None}


class ChildPipe:
    def __init__(self, server: Server) -> None:
        self.server, self.reader, self.writer = server, server.stdout, server.stdin

    async def close(self) -> str:
        await self.server.stop()
        return self.server.stderr_tail()


class InlineTray:
    async def open(self, command: str, args: list[str], env: dict[str, str]) -> Pipe:
        try:
            return ChildPipe(await spawn(command, args, env))
        except SpawnError as e:
            raise AppError(f"The command didn't start: {e}") from None

    async def status(self) -> dict[str, Any]:
        return {"connected": True, "error": None}


class NoTray:
    async def open(self, command: str, args: list[str], env: dict[str, str]) -> Pipe:
        raise Unreachable("Commands are switched off on this server (PLUGWAY_TRAY=off).")

    async def status(self) -> dict[str, Any]:
        return {"connected": False, "error": "Commands are switched off on this server (PLUGWAY_TRAY=off)."}


def make_tray(setting: str) -> Tray:
    return InlineTray() if setting == "inline" else NoTray() if setting == "off" else SocketTray(setting)


class StdioLink(Link):
    def __init__(self, pipe: Pipe, tasks: Tasks, on_exit: Callable[["StdioLink"], None]) -> None:
        super().__init__()
        self.pipe, self.tasks, self.on_exit = pipe, tasks, on_exit
        self.waiting: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self.why = "The command ended before it answered."
        self._closing: asyncio.Future[None] | None = None
        self._reader = tasks.spawn(self._read())

    async def _read(self) -> None:
        try:
            while line := await self.pipe.reader.readline():
                try:
                    m = loads(line)
                except ValueError:
                    continue                        # servers that log to stdout by mistake
                if not isinstance(m, dict):
                    continue
                if m.get("tray") == "exit":
                    self._ended(str(m.get("stderr") or ""), m.get("code"))
                elif "method" in m:
                    if m.get("id") is not None:
                        await self._send(reply_to(m))
                elif isinstance(m.get("id"), int) and (f := self.waiting.get(m["id"])) and not f.done():
                    f.set_result(m)
        except ValueError:
            self.why = "It sent a line longer than 32 MB."
        except (OSError, AppError):
            pass
        finally:
            self.alive = False
            self.tasks.spawn(self.close())

    def _ended(self, stderr: str, code: Any = None) -> None:
        tail = " ".join(stderr.split())[-300:]
        self.why = f"The command ended{f' with code {code}' if code is not None else ''}{f': {tail}' if tail else '.'}"

    async def _send(self, msg: dict[str, Any]) -> None:
        try:
            self.pipe.writer.write(json.dumps(msg, ensure_ascii=False).encode() + b"\n")
            await self.pipe.writer.drain()
        except (OSError, RuntimeError):
            raise AppError("The command ended before it answered.", reached=True) from None

    async def _exchange(self, msg: dict[str, Any]) -> dict[str, Any]:
        if not self.alive:
            raise AppError(self.why)
        f = self.waiting[msg["id"]] = asyncio.get_running_loop().create_future()
        try:
            await self._send(msg)
            return await f
        finally:
            self.waiting.pop(msg["id"], None)

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        await self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})

    def _give_up(self, rid: int, method: str) -> None:
        if self.alive and method != "initialize":
            self.tasks.spawn(self._quietly_cancel(rid))

    async def _quietly_cancel(self, rid: int) -> None:
        with contextlib.suppress(AppError, TimeoutError):
            async with asyncio.timeout(5):
                await self.notify("notifications/cancelled", {"requestId": rid, "reason": "The caller stopped waiting."})

    async def close(self) -> None:
        """Ends the command and whoever still waits for it. Safe to call more than once."""
        if self._closing:
            await asyncio.shield(self._closing)
            return
        self._closing = asyncio.get_running_loop().create_future()
        self.alive = False
        try:
            stderr = await self.pipe.close()
            if stderr and self.why.endswith("before it answered."):
                self._ended(stderr)
        finally:
            for f in self.waiting.values():
                if not f.done():
                    f.set_exception(AppError(self.why, reached=True))
            self.on_exit(self)
            self._closing.set_result(None)
            if self._reader is not asyncio.current_task():
                self._reader.cancel()
