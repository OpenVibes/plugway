"""Plugging in, changing, unplugging, and undoing, over REST."""

from __future__ import annotations

from harness import Site
from fake_mcp import FakeApp, Fakes, tool

APP = {"id", "slug", "name", "about", "color", "transport", "url", "auth", "header_name", "has_key", "key_tail", "command", "args", "env_names", "state",
       "state_since", "error", "latency_ms", "mode", "wake_rule", "idle_minutes", "held", "sleeps_at", "wake_ms", "power", "outside_use",
       "outside_note", "note", "tools", "tokens_direct", "refreshed_at", "last_call_at", "calls_24h", "errors_24h", "builtin"}


async def undo_last(site: Site, want: int = 200) -> None:
    item = (await site("GET", "/activity"))["items"][0]
    await site("POST", f"/activity/{item['id']}/undo", want=want)


async def test_the_shape(site: Site, notes: FakeApp) -> None:
    got = await site("GET", "/apps")
    app = got["apps"][0]
    assert set(app) == APP
    assert (app["slug"], app["state"], app["mode"], app["key_tail"], app["about"]) == ("notes", "on", "always", "6789", "Your notes. Search before you write.")
    assert app["power"] == {"kind": "none", "unit": None, "can": False}
    assert set(got["totals"]) == {"apps", "on", "asleep", "off", "down", "disconnected", "tools", "tokens_direct", "tokens_through"}
    one = await site("GET", f"/apps/{app['id']}")
    assert one["guide"] == notes.guide and len(one["tools"]) == 4 and "schema" not in one["tools"][0]
    assert "schema" in (await site("GET", "/apps/notes?schema=1"))["tools"][0]


async def test_only_what_can_be_read_is_plugged_in(site: Site, fakes: Fakes) -> None:
    fake = fakes.add("notes", key="right-key-000000")
    body = {"name": "Notes", "url": fake.url, "auth": "bearer", "key": "wrong-key-000000"}
    detail = (await site("POST", "/apps", body, 502))["detail"]
    assert detail == "Notes refused the key." and (await site("GET", "/apps"))["apps"] == []
    await site("POST", "/apps/test", body, 502)
    assert (await site("POST", "/apps/test", {**body, "key": fake.key}))["tools"] == 4
    assert (await site("POST", "/apps/test", {**body, "name": "", "key": fake.key}))["tools"] == 4      # the name comes later
    assert (await site("POST", "/apps", {**body, "force": True}))["app"]["tools"] == 0
    assert (await site("POST", "/apps", {**body, "key": fake.key}))["app"]["slug"] == "notes-2"
    for bad in ({"url": "ftp://x"}, {"url": "http://fake/x?api_key=123"}, {"url": ""}, {"auth": "header", "key": "abc"}, {"name": " "}):
        await site("POST", "/apps", {**body, **bad}, 400)


async def test_change_and_undo(site: Site, notes: FakeApp) -> None:
    await site("PATCH", "/apps/notes", {"note": "Careful.", "color": "#aabbcc", "name": "My notes"})
    app = (await site("GET", "/apps/notes"))["app"]
    assert (app["note"], app["color"], app["name"], app["slug"]) == ("Careful.", "#AABBCC", "My notes", "notes")
    await undo_last(site)
    assert (await site("GET", "/apps/notes"))["app"]["note"] == ""
    first = (await site("GET", "/activity"))["items"]
    assert [i["undoable"] for i in first[:2]] == [False, False] and first[1]["undone"]
    await site("POST", f"/activity/{first[1]['id']}/undo", want=409)


async def test_undo_refuses_when_changed_again(site: Site, notes: FakeApp) -> None:
    await site("PATCH", "/apps/notes", {"note": "One."})
    item = (await site("GET", "/activity"))["items"][0]
    await site("PATCH", "/apps/notes", {"note": "Two."})
    await site("POST", f"/activity/{item['id']}/undo", want=409)
    assert (await site("GET", "/apps/notes"))["app"]["note"] == "Two."


async def test_trash(site: Site, notes: FakeApp, fakes: Fakes) -> None:
    await site.rule("notes.write_note", "block")
    agent = await site.agent()
    await site("DELETE", "/apps/notes")
    assert (await agent.call("notes.search_notes", query="x")).startswith("FAILED: ")
    trash = (await site("GET", "/trash"))["apps"]
    assert trash[0]["slug"] == "notes" and trash[0]["gone_at"] > trash[0]["removed_at"]
    await site("POST", f"/trash/{trash[0]['id']}/restore")
    assert await agent.call("notes.search_notes", query="x") == "search_notes ran"
    assert (await agent.call("notes.write_note", id="1")).startswith("NOT DONE: ")
    await site("DELETE", "/apps/notes")
    await undo_last(site)
    assert await agent.call("notes.search_notes", query="x") == "search_notes ran"
    await site("DELETE", "/apps/notes")
    await site("DELETE", f"/trash/{trash[0]['id']}")
    assert (await site("GET", "/trash"))["apps"] == [] and site.core.db.q("SELECT * FROM tools") == []


async def test_power_needs_something_to_switch(site: Site, notes: FakeApp) -> None:
    detail = (await site("PATCH", "/apps/notes", {"mode": "on_demand"}, 409))["detail"]
    assert detail == "Plugway can't start or stop Notes. Link it to a power unit first, or hide it from agents instead."
    await site("POST", "/apps/notes/power", {"on": False}, 409)
    await site("PATCH", "/apps/notes", {"mode": "sometimes"}, 422)


async def test_refresh_tells_what_changed(site: Site, notes: FakeApp) -> None:
    notes.tools = [*notes.tools[1:], tool("tag_note")]
    got = await site("POST", "/apps/notes/refresh")
    assert (got["added"], got["removed"]) == (["tag_note"], ["search_notes"])


async def test_an_update_is_noticed(site: Site, notes: FakeApp) -> None:
    notes.tools, notes.guide = [*notes.tools, tool("tag_note")], "New words."
    await site.core.health.check_all()
    app = (await site("GET", "/apps/notes"))["app"]
    assert (app["tools"], app["about"]) == (5, "New words.")


async def test_a_new_address_is_tried_first(site: Site, notes: FakeApp, fakes: Fakes) -> None:
    await site("PATCH", "/apps/notes", {"key": "wrong-key-0000000"}, 502)
    agent = await site.agent()
    assert await agent.call("notes.search_notes", query="x") == "search_notes ran"
    fakes.add("moved", key="moved-key-0000000")
    app = (await site("PATCH", "/apps/notes", {"url": "http://fake/moved/mcp", "key": "moved-key-0000000"}))["app"]
    assert app["url"].endswith("/moved/mcp") and await agent.call("notes.search_notes", query="x") == "search_notes ran"
    assert len(fakes.apps["moved"].calls) == 1


async def test_profiles(site: Site, notes: FakeApp) -> None:
    p = (await site("GET", "/profiles"))["profiles"][0]
    assert set(p) == {"id", "name", "is_default", "mode", "apps", "set_id", "read_only", "wake", "pins", "keys", "policies", "tokens"}
    assert set(p["tokens"]) == {"instructions", "tools", "total", "direct"}
    await site("DELETE", "/profiles/1", want=409)
    kid = (await site("POST", "/profiles", {"name": "Kid", "apps": ["notes"], "wake": {"notes": "ask"}, "pins": ["notes.read_note"]}))["profile"]
    assert (kid["apps"], kid["wake"], kid["pins"]) == (["notes"], {"notes": "ask"}, ["notes.read_note"])
    key = (await site("POST", "/keys", {"name": "k", "profile_id": kid["id"]}))["key"]
    await site("DELETE", f"/profiles/{kid['id']}", want=409)
    await site("DELETE", f"/keys/{key['id']}")
    await site("DELETE", f"/profiles/{kid['id']}")
    await site("POST", "/profiles", {"name": "Everyday"}, 409)
    await site("PATCH", "/profiles/1", {"pins": ["notes.nope"]}, 400)


async def test_policy_undo(site: Site, notes: FakeApp) -> None:
    agent = await site.agent()
    await site.rule("notes.search_notes", "block")
    assert (await agent.call("notes.search_notes", query="x")).startswith("NOT DONE")
    await undo_last(site)
    assert await agent.call("notes.search_notes", query="x") == "search_notes ran"


async def test_instructions_undo(site: Site) -> None:
    await site("PUT", "/instructions", {"text": "One."})
    await site("PUT", "/instructions", {"text": "Two."})
    await undo_last(site)
    assert (await site("GET", "/instructions"))["text"] == "One."


async def test_settings(site: Site) -> None:
    got = await site("GET", "/settings")
    assert (got["answer_limit"], got["ask_wait_s"], got["wake_timeout_s"], got["log_days"]) == (20000, 45, 60, 30)
    await site("PATCH", "/settings", {"links": {"pingmail": {"url": "http://127.0.0.1:9", "key": "ping-key-0123456789", "on": True}}, "ask_wait_s": 5})
    got = await site("GET", "/settings")
    assert got["ask_wait_s"] == 5 and got["links"]["pingmail"]["has_key"] and "ping-key" not in str(got)
    await site("PATCH", "/settings", {"answer_limit": 3}, 400)
    assert (await site("GET", "/settings"))["answer_limit"] == 20000


async def test_usage_and_log(site: Site, notes: FakeApp) -> None:
    agent = await site.agent()
    await agent.start()
    await agent.call("notes.search_notes", query="tea and biscuits")
    notes.answers["read_note"] = lambda a: {"content": [{"type": "text", "text": "Gone."}], "isError": True}
    await agent.call("notes.read_note", id="1")
    u = await site("GET", "/usage?days=7")
    assert len(u["days"]) == 7 and u["days"][-1]["calls"] == 2 and u["days"][-1]["errors"] == 1 and u["sessions"] == 1
    assert [t["ref"] for t in u["failing"]] == ["notes.read_note"] and "Gone." in u["failing"][0]["last_error"]
    assert {t["ref"] for t in u["never"]} == {"notes.write_note", "notes.delete_note"} and u["agents"][0]["calls"] == 2
    page = await site("GET", "/calls?limit=1")
    assert page["next_before"] == page["calls"][0]["id"]
    assert (await site("GET", f"/calls?before={page['next_before']}"))["calls"][0]["tool"] == "search_notes"
    assert len((await site("GET", "/calls?q=biscuits"))["calls"]) == len((await site("GET", "/calls?status=error"))["calls"]) == 1
    assert (await site("GET", f"/calls/{page['calls'][0]['id']}"))["call"]["args"] == {"id": "1"}


async def test_pages_and_downloads(site: Site) -> None:
    for path in ("/", "/app/", "/api/docs", "/cli.py", "/power.py"):
        r = await site.http.get(path, follow_redirects=True)
        assert r.status_code == 200, path
        assert r.headers["x-content-type-options"] == "nosniff"
    assert (await site.http.get("/app/../../pyproject.toml")).status_code == 404
    assert (await site.http.get("/app/%2e%2e/%2e%2e/app.py")).status_code == 404
