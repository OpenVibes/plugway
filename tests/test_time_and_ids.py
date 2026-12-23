"""Clocks that jump, restarts, daylight saving, and request ids that two clients share."""

from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from fake_helper import FakeHelper, until
from fake_mcp import FakeApp, Fakes, tool
from harness import Clock, Site, running
from plugway.mcp_server import MOST_AT_ONCE
from plugway.usage import day_starts
from power_site import MIN, helper, notes, plug, quiet, row, site  # noqa: F401 (fixtures)

DAY = 24 * 3600


async def test_a_yes_ends_although_the_clock_was_set_back(site: Site, notes: FakeApp, clock: Clock) -> None:
    agent = await site.agent()
    await agent.call("notes.delete_note", id="1")
    await site("POST", "/approvals/1", {"decision": "hour"})
    assert await agent.call("notes.delete_note", id="1") == "delete_note ran"
    clock.ahead -= DAY
    assert (await agent.call("notes.delete_note", id="1")).startswith("NOT DONE: waiting")


async def test_an_app_sleeps_although_the_clock_was_set_back(site: Site, notes: FakeApp, clock: Clock, helper: FakeHelper) -> None:
    await site("PATCH", "/apps/notes", {"mode": "on_demand", "idle_minutes": 15})
    await (await site.agent()).call("notes.read_note", id="1")
    clock.ahead -= DAY
    site.core.control.tick()
    assert row(site)["state"] == "on"
    await quiet(site)
    assert row(site)["state"] == "asleep"


async def test_a_long_call_is_not_cut_by_a_clock_that_jumps(site: Site, notes: FakeApp, clock: Clock) -> None:
    await site("PATCH", "/apps/notes", {"mode": "on_demand", "idle_minutes": 1})
    go = asyncio.Event()

    async def slow(args: dict[str, Any]) -> str:
        await go.wait()
        return "done"

    notes.answers["read_note"] = slow
    call = asyncio.create_task((await site.agent()).call("notes.read_note", id="1"))
    await until(lambda: bool(notes.calls))
    clock.ahead += 30 * DAY
    site.core.control.tick()
    assert row(site)["state"] == "on"
    go.set()
    assert await call == "done"


async def test_a_yes_and_a_question_over_a_restart(tmp_path: Path, fakes: Fakes, clock: Clock, helper: FakeHelper) -> None:
    """Plugway ends between the yes and the call: the yes still counts, once."""
    fake = fakes.add("notes")
    async with running(tmp_path / "d", fakes, clock, power=str(helper.path)) as s:
        await s.sign_up()
        s.core.prefs.values["ask_wait_s"] = 0
        await plug(s, helper, fake)
        agent = await s.agent()
        await agent.call("notes.delete_note", id="1")
        await s("POST", "/approvals/1", {"decision": "once"})
    async with running(tmp_path / "d", fakes, clock, power=str(helper.path)) as s:
        s.core.prefs.values["ask_wait_s"] = 0
        agent.site = s
        assert await agent.call("notes.delete_note", id="1") == "delete_note ran"
        assert (await agent.call("notes.delete_note", id="1")).startswith("NOT DONE: waiting")
    assert len(fake.calls) == 1


def test_days_of_23_and_25_hours() -> None:
    def hours(day: datetime) -> list[float]:
        starts = [at for _, at in day_starts(day.timestamp(), 4, "Europe/Berlin")]
        return [(b - a) / 3600 for a, b in zip(starts, starts[1:])]

    assert hours(datetime.fromisoformat("2026-03-30T12:00+02:00")) == [24, 24, 23]
    assert hours(datetime.fromisoformat("2026-10-26T12:00+01:00")) == [24, 24, 25]
    midnight_that_is_not = day_starts(datetime.fromisoformat("2026-03-29T12:00+03:00").timestamp(), 2, "Asia/Beirut")
    assert (midnight_that_is_not[1][1] - midnight_that_is_not[0][1]) / 3600 == 24


async def test_a_revoked_key_stops_even_with_shared_ids(site: Site, notes: FakeApp) -> None:
    """Two programs with one key and no session count their requests from 1, both."""
    started, ended = 0, 0

    async def slow(args: dict[str, Any]) -> str:
        nonlocal started, ended
        started += 1
        try:
            await asyncio.sleep(30)
        finally:
            ended += 1
        return "done"

    notes.answers["read_note"] = slow
    agent = await site.agent()
    head = {"Authorization": f"Bearer {agent.token}"}
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "call", "arguments": {"tool": "notes.read_note", "arguments": {"id": "1"}}}}
    both = [asyncio.create_task(site.http.post("/mcp", json=call, headers=head)) for _ in range(2)]
    await until(lambda: started == 2)
    await site.http.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 1}}, headers=head)
    await asyncio.sleep(0.05)
    assert not any(t.done() for t in both), "nobody knows which one is meant"
    await site("DELETE", f"/keys/{agent.key['id']}")
    async with asyncio.timeout(3):
        for r in await asyncio.gather(*both):
            assert r.json()["error"]["message"] == "This request was cancelled."
    assert not site.core.mcp.running


async def test_a_huge_batch_is_refused(site: Site, notes: FakeApp) -> None:
    agent = await site.agent()
    many = [{"jsonrpc": "2.0", "id": n, "method": "ping"} for n in range(MOST_AT_ONCE + 1)]
    head = {"Authorization": f"Bearer {agent.token}"}
    assert (await site.http.post("/mcp", json=many, headers=head)).status_code == 400
    assert len((await site.http.post("/mcp", json=many[1:], headers=head)).json()) == MOST_AT_ONCE


@pytest.mark.parametrize("by", ["unit", "answer"])
async def test_a_full_key_cannot_get_an_app_by_another_way(site: Site, notes: FakeApp, fakes: Fakes, by: str) -> None:
    agent = await site.agent("full")
    if by == "unit":
        other = fakes.add("other", [tool("read_it")])
        said = await agent.call("plugway.add_app", name="Other", url=other.url, unit="compose:notes")
    else:
        fakes.apps["same"] = notes          # the same server by another address
        said = await agent.call("plugway.add_app", name="Same", url="http://fake/same/mcp")
    assert said.startswith("NOT DONE: "), said
    assert [a["slug"] for a in (await site("GET", "/apps"))["apps"] if a["slug"] != "plugway"] == ["notes"]


async def test_a_yes_from_before_the_profile_changed(site: Site, notes: FakeApp) -> None:
    """The key is moved to a stricter profile while its question is open: a late yes is refused and the call doesn't run."""
    strict = (await site("POST", "/profiles", {"name": "Strict", "apps": []}))["profile"]["id"]
    agent = await site.agent()
    site.core.prefs.values["ask_wait_s"] = 5
    call = asyncio.create_task(agent.call("notes.delete_note", id="1"))
    await until(lambda: bool(site.core.db.val("SELECT COUNT(*) FROM approvals", (), 0)))
    await site("PATCH", f"/keys/{agent.key['id']}", {"profile_id": strict})
    await site("POST", "/approvals/1", {"decision": "once"}, want=409)
    assert (await call).startswith(("NOT DONE", "FAILED"))
    assert notes.calls == []
