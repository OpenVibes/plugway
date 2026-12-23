"""Questions for the person."""

from __future__ import annotations

import asyncio

import pytest

from harness import API, Agent, Clock, Site
from fake_mcp import FakeApp


@pytest.fixture
async def agent(site: Site, notes: FakeApp) -> Agent:
    await site("PATCH", "/settings", {"ask_wait_s": 0})
    return await site.agent()


async def test_once(site: Site, notes: FakeApp, agent: Agent) -> None:
    text = await agent.call("notes.delete_note", reason="Tidying up", id="7")
    assert text == "NOT DONE: waiting for approval #1 (Notes delete_note). Make the same call again after it's allowed."
    assert await agent.call("notes.delete_note", id="7") == text                 # the same question, not a second one
    row = (await site("GET", "/approvals"))["approvals"][0]
    assert (row["reason"], row["tool"], row["kind"], row["key"]["id"]) == ("Tidying up", "delete_note", "tool", agent.key["id"])
    assert '"id": "7"' in row["args"]
    row = (await site("POST", "/approvals/1", {"decision": "once"}))["approval"]
    assert (row["status"], row["decision"], row["decided_by"]) == ("allowed", "once", "phone")
    assert (await agent.call("notes.delete_note", id="8")).startswith("NOT DONE: waiting for approval #2")
    assert await agent.call("notes.delete_note", id="7") == "delete_note ran"
    assert (await agent.call("notes.delete_note", id="7")).startswith("NOT DONE: waiting for approval #3")
    assert len(notes.calls) == 1


async def test_the_waiting_call_goes_on(site: Site, notes: FakeApp, agent: Agent) -> None:
    await site("PATCH", "/settings", {"ask_wait_s": 20})
    call = asyncio.create_task(agent.call("notes.delete_note", id="7"))
    while not (await site("GET", "/approvals"))["pending"]:
        await asyncio.sleep(0.01)
    assert notes.calls == []
    await site("POST", "/approvals/1", {"decision": "once"})
    assert await asyncio.wait_for(call, 2) == "delete_note ran"
    assert "allowed (#1)" in (await site.last_call())["note"]


async def test_one_yes_is_one_call(site: Site, notes: FakeApp, agent: Agent) -> None:
    """The same call three times at once, one `once`: it runs one time."""
    await site("PATCH", "/settings", {"ask_wait_s": 20})
    calls = [asyncio.create_task(agent.call("notes.delete_note", id="7")) for _ in range(3)]
    await asyncio.sleep(0.1)
    await site("POST", "/approvals/1", {"decision": "once"})
    said = await asyncio.wait_for(asyncio.gather(*calls), 3)
    assert sorted(s[:9] for s in said) == ["NOT DONE:", "NOT DONE:", "delete_no"] and len(notes.calls) == 1


async def test_hour(site: Site, notes: FakeApp, agent: Agent, clock: Clock) -> None:
    await agent.call("notes.delete_note", id="1")
    await site("POST", "/approvals/1", {"decision": "hour"})
    other = await site.agent()
    for n in "123":
        assert await agent.call("notes.delete_note", id=n) == "delete_note ran"
    assert (await other.call("notes.delete_note", id="1")).startswith("NOT DONE: ")
    clock.ahead += 3601
    assert (await agent.call("notes.delete_note", id="1")).startswith("NOT DONE: ")


async def test_always_becomes_the_rule(site: Site, notes: FakeApp, agent: Agent) -> None:
    await agent.call("notes.delete_note", id="1")
    await site("POST", "/approvals/1", {"decision": "always"})
    assert await agent.call("notes.delete_note", id="2") == "delete_note ran"
    t = next(t for t in (await site("GET", "/tools?q=delete"))["tools"] if t["name"] == "delete_note")
    assert (t["policy"], t["policy_from"]) == ("allow", "profile")
    item = (await site("GET", "/activity"))["items"][0]
    await site("POST", f"/activity/{item['id']}/undo")
    assert (await agent.call("notes.delete_note", id="3")).startswith("NOT DONE: ")


async def test_no_is_no_for_a_while(site: Site, notes: FakeApp, agent: Agent, clock: Clock) -> None:
    await agent.call("notes.delete_note", id="1")
    await site("POST", "/approvals/1", {"decision": "deny"})
    text = await agent.call("notes.delete_note", id="1")
    assert text.startswith("NOT DONE: the user said no") and notes.calls == []
    clock.ahead += 601
    assert "waiting for approval #2" in await agent.call("notes.delete_note", id="1")


async def test_two_answers_at_once(site: Site, notes: FakeApp, agent: Agent) -> None:
    await agent.call("notes.delete_note", id="1")
    h = {"Authorization": f"Bearer {site.token}"}
    got = await asyncio.gather(*(site.http.post(API + "/approvals/1", json={"decision": d}, headers=h) for d in ("once", "deny", "hour", "always")))
    assert sorted(r.status_code for r in got) == [200, 409, 409, 409]
    won = next(r.json()["approval"] for r in got if r.status_code == 200)
    now = (await site("GET", "/approvals?status=all"))["approvals"][0]
    assert (now["status"], now["decision"]) == (won["status"], won["decision"])
    assert (await site("GET", "/tools?q=delete_note"))["tools"][0]["policy_from"] == ("profile" if won["decision"] == "always" else "default")


async def test_once_is_forgotten_after_ten_minutes(site: Site, notes: FakeApp, agent: Agent, clock: Clock) -> None:
    await agent.call("notes.delete_note", id="1")
    await site("POST", "/approvals/1", {"decision": "once"})
    clock.ahead += 601
    assert "waiting for approval #2" in await agent.call("notes.delete_note", id="1")


async def test_old_questions_expire(site: Site, notes: FakeApp, agent: Agent, clock: Clock) -> None:
    await agent.call("notes.delete_note", id="1")
    clock.ahead += 7201
    assert (await site("GET", "/approvals"))["pending"] == 0
    assert "expired" in (await site("POST", "/approvals/1", {"decision": "once"}, 409))["detail"]


async def test_not_too_many_questions(site: Site, notes: FakeApp, agent: Agent) -> None:
    for n in range(20):
        await agent.call("notes.delete_note", id=str(n))
    assert "too many" in await agent.call("notes.delete_note", id="99")
    assert (await site("GET", "/approvals"))["pending"] == 20


async def test_phone_feed(site: Site, notes: FakeApp, agent: Agent) -> None:
    start = await site("GET", "/feed")
    assert start["events"] == []
    await agent.call("notes.delete_note", id="1")
    got = await site("GET", f"/feed?since={start['cursor']}")
    assert [(e["kind"], e["approval"]["id"]) for e in got["events"]] == [("approval", 1)] and got["pending"] == 1
    assert (await site("GET", f"/feed?since={got['cursor']}"))["events"] == []
