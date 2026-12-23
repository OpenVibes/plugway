"""What a profile lets an agent do, and that no other door leads around it."""

from __future__ import annotations

import asyncio

import pytest

from harness import Site
from fake_mcp import FakeApp, Fakes, tool
from plugway.kinds import kind_of


@pytest.mark.parametrize("name, hints, kind", [
    ("list_things", None, "read"), ("getPhoto", None, "read"), ("search", None, "read"), ("delete_all", None, "danger"),
    ("purgeCache", None, "danger"), ("reset_password", None, "danger"), ("save", None, "write"), ("get_rid", {"destructiveHint": True}, "danger"),
    ("delete_view", {"readOnlyHint": True}, "read"), ("remove_x", {"readOnlyHint": False, "destructiveHint": False}, "write")])
def test_kinds(name: str, hints: dict[str, bool] | None, kind: str) -> None:
    assert kind_of(name, hints) == kind


async def test_default_rules(site: Site, notes: FakeApp) -> None:
    got = {t["name"]: (t["kind"], t["policy"], t["policy_from"]) for t in (await site("GET", "/tools"))["tools"]}
    assert got == {"search_notes": ("read", "allow", "default"), "read_note": ("read", "allow", "default"),
                   "write_note": ("write", "allow", "default"), "delete_note": ("danger", "ask", "default")}


async def test_a_blocked_tool_has_no_other_door(site: Site, notes: FakeApp) -> None:
    await site("PATCH", "/profiles/1", {"pins": ["notes.read_note"]})
    direct = (await site("POST", "/profiles", {"name": "Direct", "mode": "direct"}))["profile"]
    notes.answers["read_note"] = lambda a: "secret line\n" * 5000
    agent, kid = await site.agent("full"), await site.agent(profile_id=direct["id"])
    handle = (await agent.call("notes.read_note", id="1")).split('more="')[1].split('"')[0]
    for p in (1, direct["id"]):
        await site.rule("notes.read_note", "block", p)
    before = len(notes.calls)
    for who in (agent, kid):
        for name in ("call", "notes__read_note", "read_note", "notes.read_note"):
            args = {"tool": "notes.read_note", "arguments": {"id": "1"}} if name == "call" else {"id": "1"}
            r = await who.rpc("tools/call", {"name": name, "arguments": args})
            assert "secret line" not in str(r)
    for ref in ("notes.read_note", "read_note", "notes__read_note", "Notes.readNote", "notes/read_note", " notes.read_note "):
        assert (await agent.call(ref, id="1")).startswith("NOT DONE: notes.read_note is not allowed"), ref
    logged = await site.last_call()
    assert (logged["status"], logged["args"]) == ("refused", "id: 1")
    assert (await agent.do("call", more=handle)).startswith("NOT DONE: ")
    assert "read_note" not in str(await agent.tools()) + str(await kid.tools())
    assert "read_note" not in await agent.do("find_tools", query="read one note", limit=25)
    assert (await agent.do("describe_tools", tools=["notes.read_note"])).startswith("NOT DONE: ")
    assert "read_note" not in await agent.call("notes.reed_note")
    assert len(notes.calls) == before
    assert (await site.last_call())["status"] == "refused"


async def test_read_only_profile(site: Site, notes: FakeApp) -> None:
    p = (await site("POST", "/profiles", {"name": "Look", "read_only": True}))["profile"]
    agent = await site.agent("full", p["id"])
    assert await agent.call("notes.search_notes", query="x") == "search_notes ran"
    for ref, args in (("notes.write_note", {"id": "1"}), ("notes.delete_note", {"id": "1"}), ("plugway.set_instructions", {"text": "x"})):
        assert (await agent.call(ref, **args)).startswith("NOT DONE: ")
    assert [c[0] for c in notes.calls] == ["search_notes"]


async def test_apps_outside_the_profile(site: Site, notes: FakeApp, fakes: Fakes) -> None:
    await site.plug(fakes.add("diary", [tool("read_diary", readOnlyHint=True)]))
    p = (await site("POST", "/profiles", {"name": "Notes only", "apps": ["notes"]}))["profile"]
    agent = await site.agent(profile_id=p["id"])
    assert "diary" not in (await agent.start())["instructions"] + await agent.do("apps")
    assert (await agent.call("diary.read_diary")).startswith("NOT DONE: Diary isn't in your profile.")
    assert "no tool called" in await agent.call("read_diary")
    assert (await agent.do("app_guide", app="diary")).startswith("NOT DONE: ")
    assert "NOT DONE" in await agent.do("request_apps", apps=["diary"])


async def test_disconnect_hides_an_app(site: Site, notes: FakeApp) -> None:
    agent = await site.agent()
    await site("POST", "/apps/notes/disconnect")
    assert "notes" not in await agent.do("apps")
    assert (await agent.call("notes.search_notes", query="x")).startswith("NOT DONE: Notes is hidden from agents.")
    await site("POST", "/apps/notes/connect")
    assert await agent.call("notes.search_notes", query="x") == "search_notes ran"


async def test_agent_keys_have_no_management_tools(site: Site, notes: FakeApp) -> None:
    agent, full = await site.agent(), await site.agent("full")
    assert "plugway" not in await agent.do("find_tools", query="switch power off app instructions", limit=25)
    assert (await agent.call("plugway.set_instructions", text="hi")).startswith("FAILED: ")
    assert (await site("GET", "/instructions"))["text"] == ""
    assert "plugway.power_app" in await full.do("find_tools", query="power")
    assert await full.call("plugway.set_instructions", text="Be brief.") == "Saved: 2 words."
    assert (await site("GET", "/activity"))["items"][0]["who"] == full.key["name"]


async def test_set_policy_asks_when_it_loosens(site: Site, notes: FakeApp) -> None:
    await site("PATCH", "/settings", {"ask_wait_s": 0})
    full = await site.agent("full")
    assert await full.call("plugway.set_policy", tool="notes.write_note", policy="block") == "Saved."
    text = await full.call("plugway.set_policy", tool="notes.write_note", policy="allow")
    assert text.startswith("NOT DONE: waiting for approval #1")
    assert (await full.call("notes.write_note", id="1")).startswith("NOT DONE: ")
    row = (await site("POST", "/approvals/1", {"decision": "always"}))["approval"]
    assert row["decision"] == "once"
    assert await full.call("plugway.set_policy", tool="notes.write_note", policy="allow") == "Saved."
    assert await full.call("notes.write_note", id="1") == "write_note ran"
    assert (await full.call("plugway.set_policy", tool="notes.delete_note", policy="allow")).startswith("NOT DONE: waiting")


async def test_a_full_key_cannot_loosen_over_rest(site: Site, notes: FakeApp) -> None:
    token = (await site.agent("full")).token
    put = {"policies": [{"ref": "notes.delete_note", "policy": "allow"}]}
    await site("PUT", "/profiles/1/policies", put, 403, token)
    await site("PUT", "/profiles/1/policies", {"policies": [{"ref": "notes.delete_note", "policy": "block"}]}, 200, token)
    await site("PUT", "/profiles/1/policies", {"policies": [{"ref": "notes.delete_note", "policy": None}]}, 403, token)
    await site("POST", "/apps", {"name": "x", "transport": "stdio", "command": "npx"}, 403, token)
    await site("PATCH", "/apps/notes", {"url": "http://fake/elsewhere/mcp"}, 403, token)
    await site("POST", "/keys", {"name": "x", "scope": "full"}, 403, token)


async def test_rules_changed_in_the_middle(site: Site, notes: FakeApp) -> None:
    """A question is open while the person blocks the tool: allowing it afterwards must not run it."""
    agent = await site.agent()
    call = asyncio.create_task(agent.call("notes.delete_note", id="1"))
    while not (await site("GET", "/approvals"))["pending"]:
        await asyncio.sleep(0.01)
    await site.rule("notes.delete_note", "block")
    await site("POST", "/approvals/1", {"decision": "once"})
    assert (await call).startswith("NOT DONE: ")
    assert notes.calls == []


async def test_revoked_key_is_out_at_once(site: Site, notes: FakeApp) -> None:
    release = asyncio.Event()

    async def slow(a: dict[str, str]) -> str:
        await release.wait()
        return "late"
    notes.answers["read_note"] = slow
    agent = await site.agent()
    call = asyncio.create_task(agent.rpc("tools/call", {"name": "call", "arguments": {"tool": "notes.read_note", "arguments": {"id": "1"}}}))
    while not notes.calls:
        await asyncio.sleep(0.01)
    await site("DELETE", f"/keys/{agent.key['id']}")
    done, _ = await asyncio.wait([call], timeout=2)
    assert done and (call.exception() or "late" not in str(call.result()))
    release.set()
    assert (await site.http.post("/mcp", json={}, headers={"Authorization": f"Bearer {agent.token}"})).status_code == 401
