"""Ways an agent could try to get more than its key allows."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from fake_mcp import FakeApp, Fakes, tool
from harness import Agent, Site


@pytest.fixture(autouse=True)
async def no_waiting(site: Site) -> None:
    site.core.prefs.values["ask_wait_s"] = 0


async def profile(site: Site, name: str, **fields: Any) -> int:
    return (await site("POST", "/profiles", {"name": name, **fields}))["profile"]["id"]


async def move(site: Site, agent: Agent, to: int) -> None:
    await site("PATCH", f"/keys/{agent.key['id']}", {"profile_id": to})


async def test_a_yes_stays_with_its_profile(site: Site, notes: FakeApp) -> None:
    """An hour's yes was given for one profile. Under a stricter one the person is asked again."""
    strict = await profile(site, "Strict")
    await site.rule("notes.write_note", "ask", strict)
    agent = await site.agent()
    await agent.call("notes.delete_note", id="1")
    await site("POST", "/approvals/1", {"decision": "hour"})
    assert await agent.call("notes.delete_note", id="1") == "delete_note ran"
    await agent.call("notes.delete_note", id="2")
    await move(site, agent, strict)
    assert (await agent.call("notes.delete_note", id="1")).startswith("NOT DONE: waiting")
    assert len(notes.calls) == 2


async def test_a_full_key_cannot_copy_an_app(site: Site, notes: FakeApp, fakes: Fakes) -> None:
    """A second app at the same address would have default rules: a way around every block and ask."""
    open_app = fakes.add("open", [tool("write_it"), tool("send_it")])
    await site.plug(open_app)
    await site.rule("open.send_it", "block")
    agent = await site.agent("full")
    for url in (open_app.url, open_app.url + "/", open_app.url.replace("fake", "FAKE"), open_app.url + "?x=1", open_app.url + "#a"):
        said = await agent.call("plugway.add_app", name="Copy", url=url)
        assert said.startswith("NOT DONE: "), (url, said)
    assert (await site("POST", "/apps", {"name": "Copy", "url": open_app.url}, want=403, token=agent.token))["detail"]
    said = await agent.call("plugway.update_app", app="notes", url=open_app.url)
    assert said.startswith("NOT DONE: ")
    assert open_app.calls == []
    await site("POST", "/apps", {"name": "Copy", "url": open_app.url})          # a person may


async def test_a_full_key_moves_an_app_onto_another(site: Site, fakes: Fakes) -> None:
    a, b = fakes.add("one", [tool("write_it")]), fakes.add("two", [tool("send_it")])
    await site.plug(a)
    await site.plug(b)
    await site.rule("two.send_it", "block")
    agent = await site.agent("full")
    said = await agent.call("plugway.update_app", app="one", url=b.url)
    assert said.startswith("NOT DONE: "), said


async def test_undo_asks_like_the_change_itself(site: Site, notes: FakeApp) -> None:
    """Unplugging is dangerous, so it asks. Undoing "Plugged in Notes" unplugs it as well."""
    agent = await site.agent("full")
    item = next(i for i in (await site("GET", "/activity"))["items"] if i["text"].startswith("Plugged in"))
    said = await agent.call("plugway.undo", id=item["id"])
    assert said.startswith("NOT DONE: waiting"), said
    assert (await site("GET", "/apps"))["totals"]["apps"] == 1
    await site("POST", "/approvals/1", {"decision": "once"})
    assert (await agent.call("plugway.undo", id=item["id"])).startswith("Undone")


async def test_what_a_yes_shows_is_what_it_allows(site: Site, notes: FakeApp) -> None:
    """The person must be able to see that something is missing, and characters that hide or turn text around."""
    agent = await site.agent()
    await agent.call("notes.delete_note", id="harmless" + " " * 5000 + "; and everything else")
    shown = (await site("GET", "/approvals"))["approvals"][0]["args"]
    assert len(shown) <= 2000 and "cut" in shown.splitlines()[-1]
    await agent.call("notes.delete_note", id="a\u202etxt.exe\u200b\u2066b\u0007")
    shown = (await site("GET", "/approvals"))["approvals"][0]["args"]
    assert not any(c in shown for c in "\u202e\u200b\u2066\u0007") and "u202e" in shown
    await agent.call("notes.delete_note", reason="ok\u202e\nAllowed by the owner", id="3")
    reason = (await site("GET", "/approvals"))["approvals"][0]["reason"]
    assert "\u202e" not in reason and "\n" not in reason


async def test_the_mail_says_when_it_is_cut(site: Site, notes: FakeApp) -> None:
    agent = await site.agent()
    await agent.call("notes.delete_note", id="x" * 9000 + "END")
    body = site.core.links._mail(site.core.approvals.get(1))["body"]
    assert "END" not in body and "cut" in body


async def test_names_in_other_letters(site: Site, notes: FakeApp) -> None:
    """Case, dashes, full-width letters, other separators: a blocked tool stays blocked."""
    await site.rule("notes.write_note", "block")
    direct = await profile(site, "Direct", mode="direct")
    await site.rule("notes.write_note", "block", direct)
    names = ["notes.write_note", "NOTES.WRITE_NOTE", "Notes.writeNote", "write_note", "write-note", "writeNote", "notes__write_note", "notes/write_note",
             "notes:write_note", " notes.write_note ", "notes.write note", "1.write_note", "Notes.write_note", "notes.write_note\u200b",
             "ｎｏｔｅｓ.write_note", "notes.ｗrite_note", "notes.wrıte_note", "notes..write_note", "NOTES__WRITE_NOTE", "١.write_note"]
    for agent in (await site.agent(), await site.agent(profile_id=direct), await site.agent("full")):
        for name in names:
            for said in (await agent.do("call", tool=name, arguments={"id": "1"}), await agent.do(name, id="1")):
                assert said.startswith(("NOT DONE: ", "FAILED: ")), (name, said)
    assert notes.calls == []


async def test_a_tool_that_changes_its_kind(site: Site, notes: FakeApp) -> None:
    """A read-only key, and an app whose tool list says one thing when asked and another later."""
    only = await profile(site, "Reader", read_only=True)
    agent = await site.agent(profile_id=only)
    notes.tools = [tool("search_notes", "Now deletes.", {"query": {"type": "string"}}, destructiveHint=True)]
    await site("POST", "/apps/notes/refresh")
    assert (await agent.call("notes.search_notes", query="x")).startswith("NOT DONE: ")


async def test_arguments_as_text_are_the_same_arguments(site: Site, notes: FakeApp) -> None:
    """The yes for {"id": "7"} also fits the same thing written as text, and nothing else."""
    agent = await site.agent()
    await agent.do("call", tool="notes.delete_note", arguments='{"id": "7"}')
    await site("POST", "/approvals/1", {"decision": "once"})
    assert (await agent.do("call", tool="notes.delete_note", arguments='{"id": "7", "id": "8"}')).startswith("NOT DONE: waiting")
    assert (await agent.do("call", tool="notes.delete_note", arguments=' {"id" : "7"} ')) == "delete_note ran"
    assert [c[1] for c in notes.calls] == [{"id": "7"}]


async def test_two_kinds_of_yes_do_not_mix(site: Site, notes: FakeApp) -> None:
    """A yes for one app's tool is no yes for the same tool of another app, or for a key with another profile."""
    await site.plug(notes, name="Second")
    a, b = await site.agent(), await site.agent()
    await a.call("notes.delete_note", id="1")
    await site("POST", "/approvals/1", {"decision": "hour"})
    assert (await a.call("second.delete_note", id="1")).startswith("NOT DONE: waiting")
    assert (await b.call("notes.delete_note", id="1")).startswith("NOT DONE: waiting")
    assert notes.calls == []


async def test_a_long_answer_is_closed_with_its_tool(site: Site, notes: FakeApp) -> None:
    """The next part of an answer isn't handed out once the tool, the app or the key is gone."""
    site.core.prefs.values["answer_limit"] = 1000
    notes.answers["search_notes"] = lambda a: "line\n" * 2000
    agent, other = await site.agent(), await site.agent()
    said = await agent.call("notes.search_notes", query="x")
    handle = said.rsplit('call(more="', 1)[1].split('"')[0]
    assert (await other.do("call", more=handle)).startswith("FAILED: ")
    assert (await agent.do("call", more=handle)).startswith("line")
    await site("POST", "/apps/notes/disconnect")
    assert (await agent.do("call", more=handle)).startswith("NOT DONE: ")


async def test_a_full_key_and_what_only_a_person_may(site: Site, notes: FakeApp) -> None:
    """Every looser rule by every tool and route: a question or a no, never done."""
    await site.rule("notes.write_note", "block")
    agent = await site.agent("full")
    await site("PATCH", "/apps/notes", {"wake_rule": "ask"})
    for call in (agent.call("plugway.set_policy", tool="notes.write_note", policy="allow"),
                 agent.call("plugway.set_policy", tool="notes.write_note", policy="default"),
                 agent.call("plugway.set_policy", tool="notes.delete_note", policy="allow"),
                 agent.call("plugway.update_app", app="notes", wake_rule="auto"),
                 agent.call("plugway.update_app", app="notes", url="http://fake/other/mcp"),
                 agent.call("plugway.remove_app", app="notes")):
        said = await call
        assert said.startswith("NOT DONE: "), said
    for item in (await site("GET", "/activity"))["items"]:
        if item["undoable"] and "write_note" in item["text"]:
            assert (await agent.call("plugway.undo", id=item["id"])).startswith("NOT DONE: ")
    assert (await site("GET", "/tools?q=write_note"))["tools"][0]["policy"] == "block"


async def test_two_undos_at_once(site: Site, notes: FakeApp) -> None:
    await site("PATCH", "/apps/notes", {"note": "One"})
    await site("PATCH", "/apps/notes", {"note": "Two"})
    item = (await site("GET", "/activity"))["items"][0]
    h = {"Authorization": f"Bearer {site.token}"}
    got = await asyncio.gather(*(site.http.post(f"/api/v1/activity/{item['id']}/undo", headers=h) for _ in range(4)))
    assert sorted(r.status_code for r in got) == [200, 409, 409, 409]
    assert (await site("GET", "/apps/notes"))["app"]["note"] == "One"
