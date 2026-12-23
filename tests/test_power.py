"""Waking, sleeping and everything that can go wrong in between, with a helper and a clock the test moves."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from fake_helper import FakeHelper, until
from fake_mcp import FakeApp, Fakes
from harness import Clock, Site, running
from plugway import power
from power_site import MIN, helper, notes, plug, quiet, row, site  # noqa: F401


async def test_sleeps_after_quiet_minutes_and_wakes_on_a_call(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agent = await site.agent()
    app = (await site("GET", "/apps/notes"))["app"]
    assert (app["mode"], app["state"], app["power"]) == ("on_demand", "on", {"kind": "helper", "unit": "compose:notes", "can": True})
    assert app["sleeps_at"]
    await quiet(site, 10)
    assert await agent.call("notes.search_notes", query="x") == "search_notes ran"
    await quiet(site, 10)                                   # twenty minutes since the start, ten since the call
    assert row(site)["state"] == "on" and not helper.log
    await quiet(site, 6)
    app = (await site("GET", "/apps/notes"))["app"]
    assert (app["state"], app["sleeps_at"], notes.up, helper.log) == ("asleep", None, False, ["stop notes"])
    assert "search_notes" in await agent.do("find_tools", query="search notes") and row(site)["state"] == "asleep"
    assert (await agent.call("notes.search_notes", query="x")).startswith("search_notes ran")
    assert helper.log == ["stop notes", "start notes"] and row(site)["state"] == "on" and row(site)["wake_ms"] is not None
    assert "woke Notes in" in (await site.last_call())["note"]


async def test_wake_ms_is_a_running_average(site: Site, notes: FakeApp) -> None:
    await quiet(site)
    site.core.apps.save(row(site)["id"], wake_ms=9000)
    await site("POST", "/apps/notes/power", {"on": True})
    await until(lambda: row(site)["state"] == "on")
    assert 6000 <= row(site)["wake_ms"] < 6400


async def test_never_stops_during_a_call(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agent, go = await site.agent(), asyncio.Event()

    async def slow(_: Any) -> str:
        await go.wait()
        return "done"
    notes.answers["search_notes"] = slow
    call = asyncio.create_task(agent.call("notes.search_notes", query="x"))
    await until(lambda: notes.calls)
    await quiet(site, 300)
    assert row(site)["state"] == "on" and not helper.log
    go.set()
    assert await call == "done"
    await quiet(site, 1)
    assert row(site)["state"] == "on"                       # the quiet minutes count from the end of the call
    await quiet(site)
    assert row(site)["state"] == "asleep"


async def test_held_and_always_stay_awake(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    await quiet(site)
    await site("POST", "/apps/notes/power", {"on": True})
    await until(lambda: row(site)["state"] == "on")
    app = (await site("GET", "/apps/notes"))["app"]
    assert app["held"] and app["sleeps_at"] is None
    await quiet(site, 600)
    assert row(site)["state"] == "on"
    await site("POST", "/apps/notes/power", {"on": False})
    assert (row(site)["state"], row(site)["held"], notes.up) == ("asleep", 0, False)
    await site("PATCH", "/apps/notes", {"mode": "always"})
    await until(lambda: row(site)["state"] == "on")
    await quiet(site, 600)
    assert row(site)["state"] == "on"


async def test_ask_first_and_the_profiles_rule_wins(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agent = await site.agent()
    await site("PATCH", "/apps/notes", {"wake_rule": "ask"})
    await quiet(site)
    said = await agent.call("notes.search_notes", query="x")
    assert said.startswith("NOT DONE: Notes is asleep. Access requested") and "start notes" not in helper.log
    asked = (await site("GET", "/approvals?status=pending"))["approvals"][0]
    assert asked["kind"] == "wake"
    await site("POST", f"/approvals/{asked['id']}", {"decision": "deny"})
    assert row(site)["state"] == "asleep"
    await site("PATCH", "/profiles/1", {"wake": {"notes": "auto"}})
    assert (await agent.call("notes.search_notes", query="x")).startswith("search_notes ran")
    await site("PATCH", "/apps/notes", {"wake_rule": "auto"})
    await site("PATCH", "/profiles/1", {"wake": {"notes": "ask"}})
    await quiet(site)
    assert (await agent.call("notes.search_notes", query="y")).startswith("NOT DONE")
    asked = (await site("GET", "/approvals?status=pending"))["approvals"][0]
    await site("POST", f"/approvals/{asked['id']}", {"decision": "once"})
    await until(lambda: row(site)["state"] == "on")


async def test_off_stays_off_for_agents(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agent = await site.agent()
    await site("PATCH", "/apps/notes", {"mode": "off"})
    assert (row(site)["state"], notes.up) == ("off", False)
    assert (await agent.call("notes.search_notes", query="x")).startswith("NOT DONE: Notes is switched off")
    assert "start notes" not in helper.log


# ---------------------------------------------------------------- trying to break it


async def test_ten_agents_share_one_wake_up(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agents = [await site.agent(name=f"Agent {i}") for i in range(10)]
    await quiet(site)
    helper.starts_in, helper.answers_in = 0.05, 0.15
    said = await asyncio.gather(*(a.call("notes.write_note", id=str(i)) for i, a in enumerate(agents)))
    assert all(s.startswith("write_note ran") for s in said)
    assert helper.count("start notes") == 1 and sorted(c[1]["id"] for c in notes.calls) == [str(i) for i in range(10)]


async def test_a_caller_that_goes_away_doesnt_stop_the_wake_up(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    await quiet(site)
    helper.starts_in = 0.1
    control = site.core.control
    first, second = asyncio.create_task(control.wake(row(site))), asyncio.create_task(control.wake(row(site)))
    await until(lambda: helper.count("start notes"))
    first.cancel()
    assert await second > 0 and row(site)["state"] == "on"


async def test_a_server_that_dies_while_waking(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agent = await site.agent()
    await quiet(site)
    helper.dies_starting.add("notes")
    said = await agent.call("notes.search_notes", query="x")
    assert said == ("FAILED: Notes stopped again right after it was started. Its own log on the server says why. Nothing was run.")
    await until(lambda: not site.core.control.stopping)
    assert row(site)["state"] == "asleep" and not notes.calls
    helper.dies_starting.clear()
    assert (await agent.call("notes.search_notes", query="x")).startswith("search_notes ran")


async def test_a_start_that_is_refused(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agent = await site.agent()
    await quiet(site)
    helper.refuse["start"] = "no such image: notes"
    said = await agent.call("notes.search_notes", query="x")
    assert said == "FAILED: Notes couldn't be started: no such image: notes. Nothing was run."
    helper.refuse.clear()
    assert (await agent.call("notes.search_notes", query="x")).startswith("search_notes ran")


async def test_a_wake_up_over_the_limit_leaves_a_clean_state(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agent = await site.agent()
    await quiet(site)
    site.core.prefs.values["wake_timeout_s"] = 0.2
    helper.answers_in = 30
    said = await agent.call("notes.search_notes", query="x")
    assert said.startswith("FAILED: Notes didn't answer within 0.2 s of being started. Try again in a minute.") and said.endswith("Nothing was run.")
    await until(lambda: not site.core.control.stopping)
    assert (row(site)["state"], helper.running, site.core.control.waking) == ("asleep", set(), {})
    helper.answers_in = 0
    site.core.prefs.values["wake_timeout_s"] = 5
    assert (await agent.call("notes.search_notes", query="x")).startswith("search_notes ran")
    assert len(notes.calls) == 1


async def test_an_always_on_app_over_the_limit_comes_up_later(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    await quiet(site)
    site.core.prefs.values["wake_timeout_s"] = 0.15
    helper.answers_in = 0.4
    await site("PATCH", "/apps/notes", {"mode": "always"})
    await until(lambda: row(site)["state"] == "down")
    assert "stop notes" not in helper.log[1:]               # still coming up, so it isn't stopped
    await until(lambda: notes.up)
    await site.core.health.check_all()
    assert row(site)["state"] == "on"


async def test_the_helper_dies_between_start_and_stop(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agent = await site.agent()
    await helper.gone()
    await quiet(site)
    app = (await site("GET", "/apps/notes"))["app"]
    assert app["state"] == "on" and app["error"] == "Notes couldn't be stopped: Plugway can't reach the power helper on the server."
    assert (await agent.call("notes.search_notes", query="x")).startswith("search_notes ran")
    settings = (await site("GET", "/settings"))["helper"]
    assert settings.pop("error").startswith("Its socket is") and settings == {"connected": False, "units": 0}
    assert (await site("GET", "/power/units"))["connected"] is False
    await site.core.health.check_all()
    assert row(site)["error"]                               # a good health check doesn't hide it
    await quiet(site, 0.5)
    assert row(site)["state"] == "on"
    await helper.listen()
    await quiet(site)
    assert (row(site)["state"], row(site)["error"], helper.log) == ("asleep", None, ["stop notes"])


async def test_the_helper_dies_in_the_middle_of_a_start(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agent = await site.agent()
    await quiet(site)
    helper.starts_in = 0.3
    call = asyncio.create_task(agent.call("notes.search_notes", query="x"))
    await until(lambda: helper.count("start notes"))
    await helper.gone()
    assert await call == "FAILED: Notes couldn't be started: Plugway can't reach the power helper on the server. Nothing was run."
    assert row(site)["state"] == "asleep"
    helper.starts_in = 0
    await helper.listen()
    assert (await agent.call("notes.search_notes", query="x")).startswith("search_notes ran")


async def test_a_call_that_races_with_the_stop(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agent = await site.agent()
    helper.stops_in = 0.15
    site.clock.ahead += 16 * MIN
    site.core.control.tick()
    assert row(site)["state"] == "asleep"
    said = await agent.call("notes.write_note", id="1")     # the server is just being stopped
    assert said.startswith("write_note ran") and helper.log == ["stop notes", "start notes"] and len(notes.calls) == 1
    # and the other way round: the call is there first
    site.clock.ahead += 16 * MIN
    call = asyncio.create_task(agent.call("notes.write_note", id="2"))
    while not site.core.control.calls:
        await asyncio.sleep(0)
    site.core.control.tick()
    assert (await call).startswith("write_note ran") and helper.count("stop notes") == 1


async def test_many_stops_and_calls_at_once(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agents = [await site.agent(name=f"Agent {i}") for i in range(4)]
    helper.starts_in = helper.stops_in = 0.004
    ran = 0

    async def work(agent: Any, n: int) -> None:
        nonlocal ran
        for i in range(12):
            said = await agent.call("notes.write_note", id=f"{n}.{i}")
            assert said.startswith("write_note ran"), said
            ran += 1
            await asyncio.sleep(0.003 * n)
    jobs = [asyncio.create_task(work(a, n)) for n, a in enumerate(agents)]
    while not all(j.done() for j in jobs):
        site.clock.ahead += 16 * MIN
        site.core.control.tick()
        await asyncio.sleep(0.002)
    await asyncio.gather(*jobs)
    ids = [c[1]["id"] for c in notes.calls]
    assert ran == 48 and len(ids) == len(set(ids)) == 48 and helper.count("stop notes") > 1


async def test_switching_off_while_it_wakes(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agent = await site.agent()
    await quiet(site)
    helper.starts_in = 0.1
    call = asyncio.create_task(agent.call("notes.search_notes", query="x"))
    await until(lambda: helper.count("start notes"))
    await site("PATCH", "/apps/notes", {"mode": "off"})
    said = await call
    assert "Notes was switched off while it was waking" in said or "is switched off" in said
    await asyncio.sleep(0.15)                               # the start had already begun; the stop has the last word
    assert row(site)["state"] == "off" and helper.log[-1] == "stop notes" and not notes.calls


# ---------------------------------------------------------------- what happens outside Plugway


async def test_started_and_stopped_outside(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    await quiet(site)
    helper.set(notes, True)
    await site.core.control.look()
    app = (await site("GET", "/apps/notes"))["app"]
    assert app["state"] == "on" and app["sleeps_at"]
    helper.set(notes, False)
    await site.core.control.look()
    assert row(site)["state"] == "asleep"
    said = [i["text"] for i in (await site("GET", "/activity"))["items"][:2]]
    assert said == ["Notes was stopped outside Plugway.", "Notes was started outside Plugway."]
    helper.set(notes, True)
    await site.core.control.look()
    await quiet(site)
    assert row(site)["state"] == "asleep" and not notes.up


async def test_an_always_on_app_stopped_outside_is_down(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agent = await site.agent()
    await site("PATCH", "/apps/notes", {"mode": "always"})
    helper.set(notes, False)
    await site.core.control.look()
    assert (row(site)["state"], row(site)["error"]) == ("down", "Notes was stopped outside Plugway.")
    said = await agent.call("notes.search_notes", query="x")
    assert said.startswith("FAILED: Notes is down since") and "stopped outside Plugway" in said
    helper.set(notes, True)
    await site.core.health.check_all()
    assert row(site)["state"] == "on"


async def test_an_off_app_started_outside_is_shown_but_stays_closed(site: Site, notes: FakeApp, helper: FakeHelper) -> None:
    agent = await site.agent()
    await site("PATCH", "/apps/notes", {"mode": "off"})
    helper.set(notes, True)
    await site.core.control.look()
    assert row(site)["state"] == "on"
    assert (await agent.call("notes.search_notes", query="x")).startswith("NOT DONE: Notes is switched off")


async def test_the_watch_runs_by_itself(site: Site, notes: FakeApp, helper: FakeHelper, monkeypatch: pytest.MonkeyPatch) -> None:
    assert power.TICK_S + power.LOOK_S < 60                 # noticed within a minute
    monkeypatch.setattr(power, "TICK_S", 0.01)
    monkeypatch.setattr(power, "LOOK_S", 0.03)
    watch = asyncio.create_task(site.core.control.loop())
    site.clock.ahead += 16 * MIN
    await until(lambda: row(site)["state"] == "asleep" and not notes.up)
    helper.set(notes, True)
    await until(lambda: row(site)["state"] == "on")
    watch.cancel()


# ---------------------------------------------------------------- starting again


async def test_a_restart_applies_every_mode(tmp_path: Path, fakes: Fakes, clock: Clock, helper: FakeHelper) -> None:
    async with running(tmp_path / "data", fakes, clock, power=str(helper.path)) as one:
        await one.sign_up()
        for name, mode in (("awake", "always"), ("lazy", "on_demand"), ("shut", "off"), ("byhand", "on_demand")):
            await plug(one, helper, fakes.add(name))
            await one("PATCH", f"/apps/{name}", {"mode": mode})
        await quiet(one)
        assert {n: row(one, n)["state"] for n in fakes.apps} == {"awake": "on", "lazy": "asleep", "shut": "off", "byhand": "asleep"}
        await one.core.control.wake(row(one, "lazy"))
        helper.starts_in = 5
        middle = asyncio.create_task(one.core.control.wake(row(one, "byhand")))
        await until(lambda: helper.count("start byhand"))
        token = one.token
    await asyncio.gather(middle, return_exceptions=True)
    helper.starts_in = 0
    for name in ("awake", "byhand"):
        helper.set(fakes.apps[name], False)
    helper.set(fakes.apps["shut"], True)                    # Plugway had stopped it; the server's own restart brought it back
    helper.log.clear()
    async with running(tmp_path / "data", fakes, clock, power=str(helper.path)) as two:
        two.token = token
        await until(lambda: row(two, "awake")["state"] == "on" and not two.core.control.stopping)
        assert helper.log.count("start awake") == 1 and helper.log.count("stop shut") == 1 and "start byhand" not in helper.log
        assert {n: row(two, n)["state"] for n in fakes.apps} == {"awake": "on", "lazy": "on", "shut": "off", "byhand": "asleep"}


async def test_starting_without_the_helper(tmp_path: Path, fakes: Fakes, clock: Clock, helper: FakeHelper) -> None:
    async with running(tmp_path / "data", fakes, clock, power=str(helper.path)) as one:
        await one.sign_up()
        await plug(one, helper, fakes.add("notes"), mode="always")
        await plug(one, helper, fakes.add("lazy"))
    await helper.gone()
    helper.set(fakes.apps["notes"], False)
    async with running(tmp_path / "data", fakes, clock, power=str(helper.path)) as two:
        assert {n: row(two, n)["state"] for n in fakes.apps} == {"notes": "on", "lazy": "on"}      # as it was
        await helper.listen()
        await two.core.control.look()
        await until(lambda: "start notes" in helper.log and row(two)["state"] == "on")
