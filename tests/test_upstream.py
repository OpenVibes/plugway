"""The connections to the apps: kept, opened again, cancelled, never sent twice."""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path
from typing import Any, AsyncIterator

import pytest

from harness import Clock, Site, running
from fake_mcp import FakeApp, Fakes

STDIO = str(Path(__file__).with_name("fake_stdio.py"))


async def until(true: Any, seconds: float = 3) -> None:
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "waited in vain"
        await asyncio.sleep(0.01)


async def test_one_session_per_key(site: Site, notes: FakeApp) -> None:
    a, b = await site.agent(), await site.agent()
    before = notes.opened
    for _ in range(3):
        await a.call("notes.search_notes", query="x")
    await b.call("notes.search_notes", query="x")
    sessions = [c[2] for c in notes.calls]
    assert len(set(sessions[:3])) == 1 and sessions[3] != sessions[0] and notes.opened == before + 2


async def test_a_forgotten_session_is_opened_again(site: Site, notes: FakeApp) -> None:
    agent = await site.agent()
    await agent.call("notes.write_note", id="1")
    notes.sessions.clear()
    assert await agent.call("notes.write_note", id="2") == "write_note ran"
    assert [c[1]["id"] for c in notes.calls] == ["1", "2"]
    notes.sessions.clear()
    said = await asyncio.gather(*(agent.call("notes.write_note", id=str(n)) for n in range(5)))
    assert said == ["write_note ran"] * 5 and len(notes.calls) == 7


async def test_quiet_sessions_are_closed(site: Site, notes: FakeApp, clock: Clock) -> None:
    agent = await site.agent()
    await agent.call("notes.search_notes", query="x")
    session = notes.calls[0][2]
    clock.ahead += 300
    await site.core.upstream.close_quiet()
    assert session not in notes.closed
    clock.ahead += 301
    await site.core.upstream.close_quiet()
    assert session in notes.closed and not site.core.upstream.slots


async def test_calls_run_side_by_side(site: Site, notes: FakeApp) -> None:
    release = asyncio.Event()

    async def slow(a: dict[str, Any]) -> str:
        await release.wait()
        return "slow"
    notes.answers["read_note"] = slow
    agent = await site.agent()
    waiting = asyncio.create_task(agent.call("notes.read_note", id="1"))
    await until(lambda: notes.calls)
    assert await asyncio.wait_for(agent.call("notes.search_notes", query="x"), 2) == "search_notes ran"
    release.set()
    assert await waiting == "slow"


async def test_time_out(site: Site, notes: FakeApp) -> None:
    async def never(a: dict[str, Any]) -> str:
        await asyncio.sleep(30)
        return ""
    notes.answers["write_note"] = never
    site.core.prefs.set("call_timeout_s", 0.1)
    agent = await site.agent()
    text = await agent.call("notes.write_note", id="1")
    assert text.startswith("FAILED: Notes didn't answer within 0.1 s.") and "may have happened" in text
    await until(lambda: notes.cancelled == 1)
    assert not any(s.busy for s in site.core.upstream.slots.values())


async def test_a_cancelled_call_leaves_nothing(site: Site, notes: FakeApp) -> None:
    async def never(a: dict[str, Any]) -> str:
        await asyncio.sleep(30)
        return ""
    notes.answers["read_note"] = never
    agent = await site.agent()
    call = asyncio.create_task(agent.rpc("tools/call", {"name": "call", "arguments": {"tool": "notes.read_note", "arguments": {"id": "1"}}}))
    await until(lambda: notes.calls)
    r = await site.http.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": agent.n}},
                             headers={"Authorization": f"Bearer {agent.token}"})
    assert r.status_code == 202
    assert (await asyncio.wait_for(call, 2))["error"]["code"] == -32800
    await until(lambda: notes.cancelled == 1)
    assert not site.core.mcp.running and not site.core.control.calls
    assert (await site.last_call())["message"] == "The agent stopped waiting."


async def test_answers_as_events(site: Site, notes: FakeApp) -> None:
    notes.sse = True
    assert await (await site.agent()).call("notes.search_notes", query="x") == "search_notes ran"


async def test_overhead_is_small(site: Site, notes: FakeApp) -> None:
    """The goal is under 15 ms on a warm session; the bound is loose because the whole suite runs at the same time."""
    agent = await site.agent()
    took = []
    for _ in range(40):
        t = time.perf_counter()
        await agent.call("notes.search_notes", query="x")
        took.append(time.perf_counter() - t)
    assert sorted(took)[20] < 0.05


# -------------------------------------------------------------------- commands


@pytest.fixture
async def pipes(tmp_path: Path, fakes: Fakes, clock: Clock) -> AsyncIterator[Site]:
    async with running(tmp_path / "data", fakes, clock, tray="inline") as s:
        await s.sign_up()
        await s("POST", "/apps", {"name": "Pipes", "transport": "stdio", "command": sys.executable, "args": [STDIO],
                                  "env": {"PIPES_TOKEN": "tok-abcdef-123456"}})
        yield s


def alive(pid: str) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False


async def test_a_command_sleeps_wakes_and_ends(pipes: Site) -> None:
    app = (await pipes("GET", "/apps/pipes"))["app"]
    assert (app["mode"], app["state"], app["env_names"], app["power"]["kind"]) == ("on_demand", "asleep", ["PIPES_TOKEN"], "stdio")
    agent = await pipes.agent()
    pid = await agent.call("pipes.pid")
    assert pid.isdecimal() and "woke Pipes in" in (await pipes.last_call())["note"]
    assert await agent.call("pipes.pid") == pid
    assert (await pipes("GET", "/apps/pipes"))["app"]["state"] == "on"
    await pipes("POST", "/apps/pipes/power", {"on": False})
    await until(lambda: not alive(pid))
    assert (await pipes("GET", "/apps/pipes"))["app"]["state"] == "asleep"
    assert await agent.call("pipes.pid") != pid


async def test_a_command_that_dies(pipes: Site) -> None:
    agent = await pipes.agent()
    text = await asyncio.wait_for(agent.call("pipes.die"), 5)
    assert text.startswith("FAILED: ") and "ended" in text
    assert (await agent.call("pipes.pid")).isdecimal()


async def test_a_command_that_never_starts(pipes: Site) -> None:
    detail = (await pipes("POST", "/apps/test", {"name": "x", "transport": "stdio", "command": sys.executable, "args": [STDIO, "--broken"]}, 502))["detail"]
    assert "soup" in detail
    await pipes("POST", "/apps/test", {"name": "x", "transport": "stdio", "command": "/no/such/command"}, 502)


async def test_the_environment_is_secret(pipes: Site) -> None:
    agent = await pipes.agent()
    assert await agent.call("pipes.env") == "•••"
    assert "tok-abcdef" not in str(await pipes("GET", "/apps")) + str(await pipes("GET", "/calls"))


async def test_ask_before_waking(pipes: Site) -> None:
    await pipes("PATCH", "/apps/pipes", {"wake_rule": "ask"})
    agent = await pipes.agent()
    assert await agent.call("pipes.pid") == "NOT DONE: Pipes is asleep. Access requested (#1); try again in a minute."
    row = (await pipes("GET", "/approvals"))["approvals"][0]
    assert (row["kind"], row["tool"]) == ("wake", None)
    await pipes("POST", "/approvals/1", {"decision": "once"})
    await until(lambda: pipes.core.apps.get("pipes")["state"] == "on")
    assert (await agent.call("pipes.pid")).isdecimal()
    full = await pipes.agent("full")
    await pipes("POST", "/apps/pipes/power", {"on": False})
    await pipes("PATCH", "/settings", {"ask_wait_s": 0})
    assert (await full.call("plugway.power_app", app="pipes", on=True)).startswith("NOT DONE: ")


async def test_request_apps(pipes: Site) -> None:
    agent = await pipes.agent()
    text = await agent.do("request_apps", apps=["pipes", "nope"], reason="work")
    assert text.splitlines()[0].startswith("- pipes: on (woke in ") and "- nope: FAILED: There is no app called nope" in text
    assert await agent.do("request_apps", apps="pipes", reason="work") == "- pipes: on"


async def test_many_callers_share_one_waking(pipes: Site) -> None:
    agents = [await pipes.agent() for _ in range(3)]
    said = await asyncio.gather(*(a.call("pipes.env") for a in agents))
    assert said == ["•••"] * 3
    assert sum("woke" in (c["note"] or "") for c in (await pipes("GET", "/calls"))["calls"]) >= 1


async def test_nothing_is_left_behind(tmp_path: Path, fakes: Fakes, clock: Clock) -> None:
    async with running(tmp_path / "data", fakes, clock, tray="inline") as s:
        await s.sign_up()
        await s("POST", "/apps", {"name": "Pipes", "transport": "stdio", "command": sys.executable, "args": [STDIO]})
        agent = await s.agent()
        pid = await agent.call("pipes.pid")
        slow = asyncio.create_task(agent.rpc("tools/call", {"name": "call", "arguments": {"tool": "pipes.slow"}}))
        await asyncio.sleep(0.1)
    slow.cancel()
    await until(lambda: not alive(pid))
