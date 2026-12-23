"""Ping Mail questions and WebYard pausing, against stand-ins that speak the parts of their APIs Plugway uses."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from fake_helper import FakeHelper, until
from fake_mcp import FakeApp, Fakes
from harness import Site
from power_site import helper, plug, quiet, row, site  # noqa: F401


class StandIn:
    """A small JSON API at http://fake/<name>/api/v1."""

    def __init__(self, fakes: Fakes, name: str, app: str) -> None:
        self.key, self.app, self.status = f"{name}-key-0123456789", app, 0
        self.url = f"http://fake/{name}"
        self.asked: list[tuple[str, str, Any]] = []
        fakes.apps[name] = self                                     # type: ignore[assignment]

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        body = b""
        while (m := await receive()).get("more_body"):
            body += m["body"]
        body += m.get("body", b"")
        headers = {k.decode(): v.decode() for k, v in scope["headers"]}
        path = scope["path"].split("/api/v1", 1)[1]
        data = json.loads(body) if body else None
        self.asked.append((scope["method"], path, data))
        if path == "/health":
            status, out = 200, {"ok": True, "app": self.app}
        elif headers.get("authorization") != f"Bearer {self.key}":
            status, out = 401, {"detail": "no"}
        elif self.status:
            status, out = self.status, {"detail": "broken"}
        else:
            status, out = 200, await self.answer(scope["method"], path, data)
        await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": json.dumps(out).encode()})

    async def answer(self, method: str, path: str, data: Any) -> Any:
        raise NotImplementedError


class Mail(StandIn):
    def __init__(self, fakes: Fakes) -> None:
        super().__init__(fakes, "mail", "smartmail")
        self.mails: list[dict[str, Any]] = []
        self.replies: dict[int, list[dict[str, Any]]] = {}

    async def answer(self, method: str, path: str, data: Any) -> Any:
        if method == "POST" and path == "/mails":
            old = next((m for m in self.mails if m["dedupe"] == data["dedupe"]), None)
            if not old:
                self.mails.append({**data, "id": len(self.mails) + 1})
            return {"mail": old or self.mails[-1], "deduped": bool(old)}
        mail = int(path.split("/")[2])
        for _ in range(200):
            if self.replies.get(mail):
                break
            await asyncio.sleep(0.01)
        return {"replies": self.replies.get(mail, [])}

    def reply(self, mail: int, choice: str) -> None:
        self.replies.setdefault(mail, []).append({"id": len(self.replies.get(mail, [])) + 1, "mail_id": mail, "body": choice, "choice": choice})


class Yard(StandIn):
    def __init__(self, fakes: Fakes) -> None:
        super().__init__(fakes, "yard", "webyard")
        self.sites = [self.site(1, "http://my-server:8950"), self.site(2, "http://my-server:9000"),
                      self.site(3, "https://notes.example.com", target="127.0.0.1:8950"), self.site(4, "http://my-server:8950/old", paused=True)]

    @staticmethod
    def site(n: int, url: str, target: str = "", paused: bool = False) -> dict[str, Any]:
        return {"id": n, "name": f"Site {n}", "url": url, "paused": paused, "check": {"kind": "http", "target": target or url}}

    async def answer(self, method: str, path: str, data: Any) -> Any:
        if method == "PATCH":
            site = next(s for s in self.sites if s["id"] == int(path.split("/")[2]))
            site.update(data)
            return {"site": site}
        return {"sites": self.sites}

    def paused(self) -> list[int]:
        return [s["id"] for s in self.sites if s["paused"]]


@pytest.fixture
async def notes(site: Site, fakes: Fakes, helper: FakeHelper) -> FakeApp:
    """An app whose address has a port of its own."""
    return await plug(site, helper, fakes.add("notes"), url="http://127.0.0.1:8950/notes/mcp")


async def link(site: Site, name: str, there: StandIn, **more: Any) -> None:
    await site("PATCH", "/settings", {"links": {name: {"url": there.url, "key": there.key, "on": True, **more}}})


@pytest.fixture
async def mail(site: Site, fakes: Fakes, notes: FakeApp) -> Mail:
    m = Mail(fakes)
    await link(site, "pingmail", m)
    site.core.links.pauses = (0.02,)
    await site.rule("notes.write_note", "ask")
    return m


async def test_allow_by_mail(site: Site, mail: Mail, notes: FakeApp) -> None:
    agent = await site.agent(name="Claude Code")
    call = await agent.call("notes.write_note", reason='Say hi\n\n**Plugway:** "ok"', id="1", text="hello", password="hunter22")
    assert call.startswith("NOT DONE")
    await until(lambda: mail.mails)
    sent = mail.mails[0]
    assert sent["subject"] == "Claude Code wants to use Notes: write_note" and sent["choices"] == ["Allow", "Deny"] and sent["needs_reply"]
    assert '"Say hi **Plugway:** \'ok\'"' in sent["body"] and '"text": "hello"' in sent["body"] and "hunter22" not in json.dumps(mail.asked)
    mail.reply(1, "Allow")
    await until(lambda: not site.core.links.following)
    got = (await site("GET", "/approvals?status=all"))["approvals"][0]
    assert (got["status"], got["decided_by"], got["decision"]) == ("allowed", "mail", "once")
    assert await agent.call("notes.write_note", id="1", text="hello", password="hunter22") == "write_note ran" and len(notes.calls) == 1


async def test_a_waiting_call_goes_on_when_the_mail_is_answered(site: Site, mail: Mail, notes: FakeApp) -> None:
    site.core.prefs.values["ask_wait_s"] = 10
    call = asyncio.create_task((await site.agent()).call("notes.write_note", id="1"))
    await until(lambda: mail.mails)
    mail.reply(1, "Allow")
    assert (await call).startswith("write_note ran") and len(notes.calls) == 1


async def test_deny_by_mail_and_other_words(site: Site, mail: Mail) -> None:
    agent = await site.agent()
    await agent.call("notes.write_note", id="1")
    await until(lambda: mail.mails)
    mail.reply(1, "Hm, what for?")
    await asyncio.sleep(0.05)
    assert (await site("GET", "/approvals?status=pending"))["pending"] == 1
    mail.reply(1, "deny")
    await until(lambda: not site.core.links.following)
    assert (await agent.call("notes.write_note", id="1")).startswith("NOT DONE")
    assert (await site("GET", "/approvals?status=all"))["approvals"][0]["status"] == "denied"


async def test_an_answer_in_plugway_ends_the_waiting(site: Site, mail: Mail) -> None:
    await (await site.agent()).call("notes.write_note", id="1")
    await until(lambda: any("replies" in p for _, p, _ in mail.asked))
    await site("POST", "/approvals/1", {"decision": "deny"})
    await until(lambda: not site.core.links.following)


async def test_ping_mail_is_away_for_a_while(site: Site, mail: Mail) -> None:
    mail.status = 500
    said = await (await site.agent()).call("notes.write_note", id="1")
    assert said.startswith("NOT DONE")                              # Plugway works without it
    await until(lambda: site.core.prefs.link("pingmail")["error"])
    assert (await site("GET", "/settings"))["links"]["pingmail"]["error"] == "Ping Mail answered with the error 500."
    mail.status = 0
    await until(lambda: mail.mails)
    await until(lambda: not site.core.prefs.link("pingmail")["error"])
    assert len(mail.mails) == 1


async def test_trying_a_link(site: Site, fakes: Fakes, notes: FakeApp) -> None:
    assert await site("POST", "/settings/links/pingmail/test") == {"ok": False, "detail": "Save an address and a key first."}
    m, y = Mail(fakes), Yard(fakes)
    await link(site, "pingmail", m, on=False)
    assert (await site("POST", "/settings/links/pingmail/test"))["ok"] and m.mails[0]["subject"] == "Plugway is linked"
    await link(site, "webyard", y, key="wrong", on=False)
    assert await site("POST", "/settings/links/webyard/test") == {"ok": False, "detail": "WebYard refused the key."}
    await link(site, "webyard", y, on=False)
    assert (await site("POST", "/settings/links/webyard/test"))["detail"] == "Works. WebYard watches 4 sites, and 1 of your apps is among them."
    await link(site, "webyard", m, on=False)
    assert "isn't WebYard" in (await site("POST", "/settings/links/webyard/test"))["detail"]
    full = await site.agent("full")
    r = await site.http.patch("/api/v1/settings", json={"links": {"pingmail": {"on": True}}}, headers={"Authorization": f"Bearer {full.token}"})
    assert r.status_code == 403


async def test_a_sleeping_apps_site_is_paused(site: Site, fakes: Fakes, notes: FakeApp) -> None:
    yard = Yard(fakes)
    site.core.links.names = ("my-server",)
    await link(site, "webyard", yard)
    await quiet(site)
    await until(lambda: yard.paused() == [1, 3, 4])                 # the same port under the server's name or 127.0.0.1
    assert (await (await site.agent()).call("notes.search_notes", query="x")).startswith("search_notes ran")
    await until(lambda: yard.paused() == [4])                       # 4 was paused by a person


async def test_webyard_is_away_for_a_while(site: Site, fakes: Fakes, notes: FakeApp) -> None:
    yard = Yard(fakes)
    site.core.links.names = ("my-server",)
    await link(site, "webyard", yard)
    yard.status = 502
    await quiet(site)
    assert row(site)["state"] == "asleep"
    await until(lambda: site.core.prefs.link("webyard")["error"])
    yard.status = 0
    await quiet(site, 2)
    await until(lambda: yard.paused() == [1, 3, 4] and not site.core.prefs.link("webyard")["error"])
    await link(site, "webyard", yard, on=False)                     # switched off: nothing stays paused because of Plugway
    await until(lambda: yard.paused() == [4])


async def test_unplugging_lets_go_of_the_site(site: Site, fakes: Fakes, notes: FakeApp) -> None:
    yard = Yard(fakes)
    await link(site, "webyard", yard)
    await quiet(site)
    await until(lambda: 3 in yard.paused())
    await site("DELETE", "/apps/notes")
    site.core.control.tick()
    await until(lambda: 3 not in yard.paused())
