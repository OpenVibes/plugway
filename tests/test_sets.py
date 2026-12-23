"""Task sets keep their apps awake together, and give them back to their own modes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from fake_helper import FakeHelper, until
from fake_mcp import FakeApp, Fakes
from harness import Clock, Site, running
from power_site import helper, notes, plug, quiet, row, site  # noqa: F401


@pytest.fixture
async def books(site: Site, notes: FakeApp, helper: FakeHelper, fakes: Fakes) -> FakeApp:
    return await plug(site, helper, fakes.add("books"))


async def make(site: Site, *apps: str, name: str = "Writing", **more: Any) -> int:
    return (await site("POST", "/sets", {"name": name, "apps": list(apps), **more}))["set"]["id"]


async def switch(site: Site, set_id: int, on: bool) -> dict[str, Any]:
    return (await site("POST", f"/sets/{set_id}/switch", {"on": on}))["set"]


def states(site: Site) -> dict[str, str]:
    return {a["slug"]: a["state"] for a in site.core.apps.all()}


async def test_a_set_wakes_its_apps_and_keeps_them_awake(site: Site, books: FakeApp) -> None:
    await quiet(site)
    set_id = await make(site, "notes", "books", idle_minutes=60)
    got = await switch(site, set_id, True)
    assert set(got) == {"id", "name", "apps", "on", "on_since", "idle_minutes", "last_call_at", "ends_at"} and got["on"] and got["ends_at"]
    await until(lambda: states(site) == {"notes": "on", "books": "on"})
    await quiet(site, 50)
    assert states(site) == {"notes": "on", "books": "on"} and (await site("GET", "/apps/notes"))["app"]["sleeps_at"] is None
    await (await site.agent()).call("books.search_notes", query="x")
    await quiet(site, 50)                                       # a call to one of them counts for the whole set
    assert states(site) == {"notes": "on", "books": "on"}
    await quiet(site, 11)
    await quiet(site, 0)
    assert states(site) == {"notes": "asleep", "books": "asleep"} and not (await site("GET", "/sets"))["sets"][0]["on"]
    assert (await site("GET", "/activity"))["items"][0]["text"] == "The set Writing switched itself off after 60 quiet minutes."


async def test_switching_off_gives_apps_back_to_their_own_mode(site: Site, books: FakeApp) -> None:
    await site("PATCH", "/apps/books", {"mode": "off"})
    set_id = await make(site, "notes", "books")
    await switch(site, set_id, True)
    await until(lambda: states(site)["books"] == "on")
    agent = await site.agent()
    assert (await agent.call("books.search_notes", query="x")).startswith("search_notes ran")
    await agent.call("notes.search_notes", query="x")
    await switch(site, set_id, False)
    await until(lambda: not site.core.control.stopping)
    assert states(site) == {"notes": "on", "books": "off"}      # notes was just used: its own quiet minutes go on
    await quiet(site)
    assert states(site)["notes"] == "asleep"


async def test_two_sets_with_the_same_app(site: Site, books: FakeApp) -> None:
    first, second = await make(site, "notes", "books"), await make(site, "notes", name="Reading")
    await switch(site, first, True)
    await switch(site, second, True)
    site.clock.ahead += 16 * 60
    await switch(site, first, False)
    await until(lambda: not site.core.control.stopping)
    assert states(site) == {"notes": "on", "books": "asleep"}
    await site("PATCH", f"/sets/{second}", {"apps": ["books"]})
    await until(lambda: states(site) == {"notes": "asleep", "books": "on"})


async def test_a_set_is_no_way_around_the_rules(site: Site, books: FakeApp) -> None:
    helper_agent = await site.agent("full")
    await quiet(site)
    await site("PATCH", "/apps/notes", {"wake_rule": "ask"})
    await site("PATCH", "/apps/books", {"mode": "off"})
    a, b = await make(site, "notes", name="A"), await make(site, "books", name="B")
    for set_id in (a, b):
        r = await site.http.post(f"/api/v1/sets/{set_id}/switch", json={"on": True}, headers={"Authorization": f"Bearer {helper_agent.token}"})
        assert r.status_code == 403, r.text
    assert states(site) == {"notes": "asleep", "books": "off"}
    said = await helper_agent.call("plugway.switch_set", name="A", on=True)
    assert said.startswith("NOT DONE") and states(site)["notes"] == "asleep"


async def test_a_profile_can_show_a_sets_apps(site: Site, books: FakeApp) -> None:
    set_id = await make(site, "notes")
    profile = (await site("POST", "/profiles", {"name": "Writer", "set_id": set_id}))["profile"]
    agent = await site.agent(profile_id=profile["id"])
    assert "books" not in await agent.do("apps") and "notes" in (await agent.do("apps")).lower()
    await site("PATCH", f"/sets/{set_id}", {"apps": ["books"]})
    assert "books" in (await agent.do("apps")).lower()
    full = await site.agent("full")
    assert (await full.call("plugway.save_set", name="Writing", apps=["books", "notes"])).startswith("NOT DONE")
    await site("DELETE", f"/sets/{set_id}", want=409)


async def test_checks_and_undo(site: Site, books: FakeApp) -> None:
    set_id = await make(site, "notes", "notes")
    assert (await site("GET", "/sets"))["sets"][0]["apps"] == ["notes"]
    await site("POST", "/sets", {"name": "writing", "apps": []}, want=409)
    await site("POST", "/sets", {"name": " "}, want=400)
    await site("POST", "/sets", {"name": "X", "apps": ["nothing"]}, want=404)
    await site("PATCH", f"/sets/{set_id}", {"idle_minutes": 0}, want=400)
    await site("PATCH", f"/sets/{set_id}", {"name": "Letters", "idle_minutes": 30})
    item = (await site("GET", "/activity"))["items"][0]
    assert item["undoable"]
    await site("POST", f"/activity/{item['id']}/undo")
    got = (await site("GET", "/sets"))["sets"][0]
    assert (got["name"], got["idle_minutes"]) == ("Writing", 120)
    await site("DELETE", f"/sets/{set_id}")
    await site("POST", f"/activity/{(await site('GET', '/activity'))['items'][0]['id']}/undo")
    assert (await site("GET", "/sets"))["sets"][0]["id"] == set_id
    await site("DELETE", "/apps/notes")
    assert (await site("GET", "/sets"))["sets"][0]["apps"] == []


async def test_a_full_key_manages_sets(site: Site, books: FakeApp) -> None:
    full = await site.agent("full")
    assert await full.call("plugway.list_sets") == "There are no sets yet."
    assert await full.call("plugway.save_set", name="Letters", apps=["notes"], idle_minutes=20) == "Saved. Letters: off, apps: notes"
    assert await full.call("plugway.switch_set", name="letters", on=True) == "Letters: on, apps: notes"
    assert "There is no set called Nope" in await full.call("plugway.switch_set", name="Nope", on=True)


async def test_a_set_stays_on_over_a_restart(tmp_path: Path, fakes: Fakes, clock: Clock, helper: FakeHelper) -> None:
    async with running(tmp_path / "data", fakes, clock, power=str(helper.path)) as one:
        await one.sign_up()
        await plug(one, helper, fakes.add("notes"))
        await switch(one, await make(one, "notes"), True)
    helper.set(fakes.apps["notes"], False)
    async with running(tmp_path / "data", fakes, clock, power=str(helper.path)) as two:
        await until(lambda: row(two)["state"] == "on")
        assert helper.log == ["start notes"]
