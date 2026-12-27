"""`plugway demo`: a throwaway Plugway on 127.0.0.1 with ten small MCP servers behind it. Nothing of it is kept."""

from __future__ import annotations

import asyncio
import logging
import os
import random
import shutil
import signal
import socket
import sys
import tempfile
from contextlib import suppress
from pathlib import Path

import uvicorn

from .app import create_app
from .config import Settings
from .core import Core
from .demo_host import Host
from .demo_seed import EMAIL, PASSWORD, Clock, live_call, seed
from .tasks import Tasks

log = logging.getLogger("plugway")


class Quiet(uvicorn.Server):
    """A server that leaves signals alone: uvicorn would end the process before the demo has cleaned up."""

    async def serve(self, sockets: list | None = None) -> None:
        await self._serve(sockets)


async def start(server: uvicorn.Server, tasks: Tasks) -> asyncio.Task[None]:
    task = tasks.spawn(server.serve())
    while not server.started and not task.done():
        await asyncio.sleep(0.02)
    return task


async def _tick(core: Core, keys: list) -> None:
    dice, tasks = random.Random(), Tasks()
    try:
        while True:
            await asyncio.sleep(dice.uniform(3, 11))
            tasks.spawn(live_call(core, keys, dice))
    finally:
        await tasks.close()


def _free(port: int) -> None:
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            raise SystemExit(f"Port {port} is taken. The demo needs two ports in a row; choose another one with --port.") from None


async def _demo(port: int, data: Path, tick: bool) -> None:
    _free(port)
    _free(port + 1)
    clock, tasks = Clock(), Tasks()
    host = Host(port + 1)
    # the demo's own servers never keep a connection waiting at the end
    servers = Quiet(uvicorn.Config(host.app, host="127.0.0.1", port=host.port, log_level="error", timeout_graceful_shutdown=1))
    servers_task = await start(servers, tasks)
    helper = await host.helper(data / "power.sock")
    settings = Settings(data=data, bind="127.0.0.1", port=port, public_url=f"http://127.0.0.1:{port}",
                        tz=Settings.from_env().tz, tray="inline", power=str(data / "power.sock"))
    app = create_app(settings, clock=clock)
    core: Core = app.state.core
    keys = await seed(core, host, clock)
    main = Quiet(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", timeout_graceful_shutdown=2))

    async def hello() -> None:
        while not main.started:
            await asyncio.sleep(0.05)
        print(f"Plugway demo: http://127.0.0.1:{port}/app/\n  Sign in: {EMAIL} / {PASSWORD}\n  MCP:     http://127.0.0.1:{port}/mcp\n"
              f"  Key:     {keys[0][0]}\nEverything is made up and gone when you stop it (Ctrl-C).", flush=True)
        if tick:
            await _tick(core, keys)

    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, setattr, main, "should_exit", True)
    tasks.spawn(hello())
    try:
        await main.serve()
    finally:
        helper.close()
        servers.should_exit = True
        with suppress(asyncio.CancelledError):
            await servers_task
        await tasks.close()


def run_demo(port: int) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    data = Path(tempfile.mkdtemp(prefix="plugway-demo-"))
    try:
        asyncio.run(_demo(port, data, os.environ.get("PLUGWAY_DEMO_TICK", "1") != "0"))
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(data, ignore_errors=True)
    return 0
