"""The tray's container restarts on its own: a call that comes in that moment waits for it instead of failing."""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

import pytest

from fake_mcp import Fakes, short_dir
from harness import Clock, running
from plugway.stdio import SocketTray
from plugway.wire import Unreachable
from test_together import a_tray

PIPES = {"name": "Pipes", "transport": "stdio", "command": sys.executable, "args": [str(Path(__file__).with_name("fake_stdio.py"))]}


async def test_a_call_while_the_tray_restarts(tmp_path: Path, fakes: Fakes, clock: Clock) -> None:
    with short_dir() as folder:
        async with running(tmp_path / "data", fakes, clock, tray=f"{folder}/tray/tray.sock") as site:
            await site.sign_up()
            async with a_tray(folder):
                await site("POST", "/apps", PIPES)
                agent = await site.agent()
                first = int((await agent.call("pipes.pid")).split()[0])
            call = asyncio.create_task(agent.call("pipes.pid"))
            await asyncio.sleep(1)
            async with a_tray(folder):
                said = await call
                assert said.split()[0].isdigit() and int(said.split()[0]) != first, said


async def test_a_tray_that_stays_away_is_said_soon() -> None:
    with short_dir() as folder:
        tray, began = SocketTray(f"{folder}/none.sock"), time.monotonic()
        assert not (await tray.status())["connected"]
        assert time.monotonic() - began < 0.5, "Settings doesn't wait"
        with pytest.raises(Unreachable, match="Start Plugway's tray container"):
            await tray.open("cat", [], {})
        assert 2.5 < time.monotonic() - began < 4


async def test_a_request_is_sent_only_once() -> None:
    """Once the tray has taken the connection nothing is repeated: the command may have been started."""
    asked = 0

    async def hang_up(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal asked
        asked += bool(await reader.readline())
        writer.close()

    with short_dir() as folder:
        async with await asyncio.start_unix_server(hang_up, f"{folder}/t.sock"):
            with pytest.raises(Exception, match="didn't start"):
                await SocketTray(f"{folder}/t.sock").open("cat", [], {})
        assert asked == 1
