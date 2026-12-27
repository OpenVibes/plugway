"""An app's key goes to the app, and nowhere else."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from harness import Site
from fake_mcp import FakeApp

KEY = "notes-key-0123456789"


async def test_a_key_is_never_seen_again(site: Site, notes: FakeApp, caplog: pytest.LogCaptureFixture, tmp_path: Path) -> None:
    caplog.set_level(logging.DEBUG)
    full = await site.agent("full")
    notes.answers["search_notes"] = lambda a: f"your header was Bearer {KEY}"
    notes.answers["read_note"] = lambda a: {"content": [{"type": "text", "text": f"bad key {KEY}"}], "isError": True}
    notes.answers["write_note"] = lambda a: {"code": -1, "message": f"no {KEY}"}
    said = [await full.call("notes.search_notes", query=KEY), await full.call("notes.read_note", id=KEY), await full.call("notes.write_note", id="1"),
            await full.call("plugway.recent_calls"), await full.call("plugway.list_apps"), await full.call("plugway.changes"),
            await full.call("plugway.recent_activity"), await full.call("notes.search_notes", qery=KEY),
            await full.call("plugway.update_app", app="notes", key="another-key-987654321")]
    paths = ("/apps", "/apps/notes?schema=1", "/calls", "/usage", "/activity", "/changes", "/feed", "/settings", "/tools", "/approvals?status=all",
             "/trash", "/profiles")
    for path in paths:
        for token in (site.token, full.token):
            said.append(json.dumps(await site("GET", path, token=token)))
    for c in (await site("GET", "/calls"))["calls"]:
        said.append(json.dumps(await site("GET", f"/calls/{c['id']}")))
    said += [r.getMessage() for r in caplog.records]
    for text in said:
        assert KEY not in text and "another-key-987654321" not in text, text[:300]
    assert "•••" in said[0]
    data = b"".join(p.read_bytes() for p in (tmp_path / "data").rglob("*") if p.is_file())
    assert KEY.encode() not in data and b"another-key" not in data


async def test_arguments_are_hidden_but_sent(site: Site, notes: FakeApp) -> None:
    agent = await site.agent()
    await agent.call("notes.write_note", id="1", password="hunter2hunter2", text="token ghp_" + "a" * 36)
    assert notes.calls[0][1]["password"] == "hunter2hunter2"
    call = (await site("GET", f"/calls/{(await site.last_call())['id']}"))["call"]
    assert call["args"] == {"id": "1", "password": "•••", "text": "token •••"}


async def test_approvals_hide_secrets(site: Site, notes: FakeApp) -> None:
    await site("PATCH", "/settings", {"ask_wait_s": 0})
    await site.rule("notes.write_note", "ask")
    agent = await site.agent()
    await agent.call("notes.write_note", reason=f"key {KEY}", id="1", password="hunter2hunter2")
    text = json.dumps(await site("GET", "/approvals")) + json.dumps(await site("GET", "/feed?since=0"))
    assert "hunter2" not in text and KEY not in text


async def test_keys_see_no_part_of_a_secret(site: Site, notes: FakeApp) -> None:
    for scope in ("read", "full"):
        assert (await site("GET", "/apps", token=(await site.agent(scope)).token))["apps"][0]["key_tail"] == ""


async def test_adding_an_app_with_a_key_hides_it(site: Site) -> None:
    full = await site.agent("full")
    text = await full.call("plugway.add_app", name="Papers", url=site.fakes.add("papers", key=KEY).url, key=KEY)
    assert text.startswith("Plugged in Papers")
    assert KEY not in json.dumps(await site("GET", f"/calls/{(await site.last_call())['id']}"))


async def test_a_redirect_does_not_carry_the_key_away(site: Site, notes: FakeApp) -> None:
    async def redirect(scope: dict, receive: object, send: object) -> None:
        await send({"type": "http.response.start", "status": 307, "headers": [(b"location", b"http://elsewhere/mcp")]})  # type: ignore[operator]
        await send({"type": "http.response.body", "body": b""})                                                           # type: ignore[operator]
    site.fakes.apps["away"] = redirect                                                                                    # type: ignore[assignment]
    detail = (await site("POST", "/apps/test", {"name": "x", "url": "http://fake/away/mcp", "key": KEY}, 502))["detail"]
    assert "redirects somewhere else" in detail


async def test_changes_never_leaks_secrets_headers_urls_or_calls(site: Site, notes: FakeApp) -> None:
    """Keys, tokens, headers, password URLs, and call arguments or answers never appear in `changes`."""
    full = await site.agent("full", name="Bearer topsecret_tok_99")
    read_k = await site.agent("read", name="X-Api-Key: hdr_secret_42")
    agent = await site.agent("agent", name="http://alice:urlpass99@internal/mcp")

    # Configure header-auth app, link key, instructions, and run agent calls with secret args & answers.
    hdr_app = site.fakes.add("vaulted")
    hdr_secret = "vaulted-key-secret-999"
    await site("POST", "/apps", {"name": "Vaulted", "url": hdr_app.url, "auth": "header", "header_name": "X-Custom-Secret", "key": hdr_secret})
    await site("PATCH", "/settings", {"links": {"pingmail": {"url": "http://127.0.0.1:9", "key": "smk_link_secret_0123456789abcdef", "on": True}}})
    await site("PUT", "/instructions", {"text": "NEVER_IN_CHANGES_INSTRUCTIONS"})

    notes.answers["search_notes"] = lambda a: "SECRET_CALL_ANSWER_PAYLOAD"
    before_count = len((await site("GET", "/changes?limit=200"))["changes"])
    assert await agent.call("notes.search_notes", query="SECRET_CALL_ARG_PAYLOAD") == "SECRET_CALL_ANSWER_PAYLOAD"
    await agent.call("notes.write_note", id="1", password="SECRET_PASSWORD_ARG")
    # Calls of agents are not changes.
    assert len((await site("GET", "/changes?limit=200"))["changes"]) == before_count

    # Also test a legacy/injected row containing secret shapes, headers, or URL passwords.
    site.core.db.insert("activity", {
        "at": site.clock(), "who": "Authorization: Bearer raw_hdr_secret_88", "via": "web",
        "text": "Tried http://bob:pw_in_url_77@host/mcp with Cookie: sess_cookie_55 and X-Api-Key: k_secret_66 and " + full.token,
        "kind": "plugway.app.updated", "object": "app:1", "title": "ghp_" + "z" * 36, "actor_type": "me",
    })

    rest_text = json.dumps(await site("GET", "/changes?limit=200", token=read_k.token))
    mcp_text = await full.call("plugway.changes", limit=200)
    combined = rest_text + "\n" + mcp_text

    forbidden = [
        KEY, hdr_secret, "X-Custom-Secret", "smk_link_secret_0123456789abcdef",
        full.token, read_k.token, agent.token, site.token,
        "topsecret_tok_99", "hdr_secret_42", "urlpass99", "pw_in_url_77",
        "raw_hdr_secret_88", "sess_cookie_55", "k_secret_66", "ghp_" + "z" * 36,
        "SECRET_CALL_ARG_PAYLOAD", "SECRET_CALL_ANSWER_PAYLOAD", "SECRET_PASSWORD_ARG",
        "NEVER_IN_CHANGES_INSTRUCTIONS",
    ]
    for secret in forbidden:
        assert secret not in combined, f"leaked {secret!r} in changes"
