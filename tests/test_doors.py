"""The web side: who gets in without a session, what other sites can do, and what strange input does."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import pytest

from fake_mcp import FakeApp
from harness import API, EMAIL, PASSWORD, Site


async def cookie(site: Site) -> str:
    r = await site.http.post(API + "/auth/login", json={"email": EMAIL, "password": PASSWORD})
    site.http.cookies.clear()
    return r.headers["set-cookie"].split(";")[0]


async def test_the_docs_cannot_act_for_the_person(site: Site) -> None:
    """The API's page takes its script from another host. On Plugway's own origin that script could use the person's cookie."""
    r = await site.http.get("/api/docs")
    policy = r.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in policy and "cdn" not in policy and "http" not in policy
    assert "https://" not in r.text and "<script" not in r.text


async def test_pages_cannot_be_framed(site: Site) -> None:
    for path in ("/", "/app/", "/api/docs", "/api/openapi.json", "/cli.py", "/api/v1/health", "/nothing", "/app/nothing"):
        r = await site.http.get(path, follow_redirects=True)
        assert "frame-ancestors 'none'" in r.headers.get("content-security-policy", ""), path
        assert "access-control-allow-origin" not in r.headers, path


@pytest.mark.parametrize("host", ["x/api/v1/health?", "x/api/v1/health#", "plugway/api/v1/auth/login?", "[", "a:b", ""])
async def test_a_strange_host_opens_nothing(site: Site, host: str) -> None:
    for method, path in (("GET", "/apps"), ("GET", "/settings"), ("POST", "/keys")):
        r = await site.http.request(method, API + path, headers={"Host": host}, json={} if method == "POST" else None)
        assert r.status_code == 401, (path, r.status_code, r.text)


@pytest.mark.parametrize("path", ["//api/v1/apps", "/api//v1/apps", "/API/v1/apps", "/api/v1/../v1/apps", "/api/v1/apps/", "/app/..%2fapi/v1/apps",
                                  "/api/v1/%61pps", "/api/v1/apps%00", "/api/v1/apps;x", "/api/v1/health/../apps"])
async def test_a_strange_path_opens_nothing(site: Site, notes: FakeApp, path: str) -> None:
    for scheme in ("http://plugway",):
        r = await site.http.get(scheme + path)
        assert "notes" not in r.text.lower() and r.status_code in (301, 307, 400, 401, 404), (path, r.status_code)


async def test_another_site_cannot_use_the_cookie(site: Site, notes: FakeApp) -> None:
    """What a form or a script on another site can send: never the header, never a JSON type without a preflight."""
    name, value = (await cookie(site)).split("=", 1)
    for kind in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x"):
        for method, path, body in (("POST", "/apps/notes/disconnect", {}), ("POST", "/keys", {"name": "x", "scope": "full"}),
                                   ("DELETE", "/apps/notes", {}), ("POST", "/auth/logout", {})):
            r = await site.http.request(method, API + path, content=json.dumps(body), headers={"Content-Type": kind, "Cookie": f"{name}={value}"})
            assert r.status_code == 403, (kind, path, r.status_code)
    r = await site.http.options(API + "/apps", headers={"Origin": "http://evil", "Access-Control-Request-Method": "POST",
                                                        "Access-Control-Request-Headers": "x-plugway"})
    assert "access-control-allow-origin" not in r.headers
    r = await site.http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers={"Cookie": f"{name}={value}", "X-Plugway": "1"})
    assert r.status_code == 401


@pytest.mark.parametrize("kind", ["text/plain", "application/x-www-form-urlencoded", None])
async def test_another_site_cannot_sign_someone_in(site: Site, kind: str | None) -> None:
    """Signing in as somebody else, or making the first account of a new server, from a form on another site."""
    body = json.dumps({"email": EMAIL, "password": PASSWORD})
    for path in ("/auth/login", "/auth/register"):
        r = await site.http.post(API + path, content=body.encode(), headers={"Content-Type": kind} if kind else {})
        assert r.status_code in (403, 415, 422) and "set-cookie" not in r.headers, (path, r.status_code)


async def test_the_cookie(site: Site) -> None:
    r = await site.http.post(API + "/auth/login", json={"email": EMAIL, "password": PASSWORD})
    flags = r.headers["set-cookie"].lower()
    assert "httponly" in flags and ("samesite=lax" in flags or "samesite=strict" in flags)


@pytest.mark.parametrize("url", ["http://[", "http://x:99999/mcp", "http://x:port/mcp", "http://[::1", "http://a b/", "http://x/\u0000", "http://\ud83d/",
                                 "http://x\n.y/mcp"])
async def test_strange_addresses_are_refused_in_a_sentence(site: Site, notes: FakeApp, url: str) -> None:
    for method, path, body in (("POST", "/apps", {"name": "X", "url": url, "force": True}), ("POST", "/apps/test", {"name": "X", "url": url}),
                               ("PATCH", "/apps/notes", {"url": url, "force": True}),
                               ("PATCH", "/settings", {"links": {"webyard": {"url": url, "key": "k", "on": True}}})):
        r = await site.http.request(method, API + path, content=json.dumps(body),
                                    headers={"Authorization": f"Bearer {site.token}", "Content-Type": "application/json"})
        assert r.status_code in (400, 422, 502), (path, url, r.status_code, r.text)
    await site("GET", "/catalog")


async def test_strange_numbers(site: Site, notes: FakeApp) -> None:
    huge = "9" * 5000
    for path in (f"/apps/{huge}", f"/calls?before={huge}", f"/feed?since={huge}", f"/approvals?before={huge}", f"/calls/{huge}", f"/calls?key={huge}",
                 f"/activity?before={'9' * 25}", f"/calls/{'9' * 25}", f"/profiles/{'9' * 25}/preview", f"/apps/{'9' * 25}", f"/tools?profile={'9' * 25}"):
        r = await site.http.get(API + path, headers={"Authorization": f"Bearer {site.token}"})
        assert r.status_code in (200, 400, 404, 422), (path[:30], r.status_code)
    r = await site.http.post(API + "/approvals/1", content='{"decision": NaN}', headers={"Authorization": f"Bearer {site.token}",
                                                                                         "Content-Type": "application/json"})
    assert r.status_code == 422
    r = await site.http.patch(API + "/apps/notes", content='{"note": "half \\ud83d"}',
                              headers={"Authorization": f"Bearer {site.token}", "Content-Type": "application/json"})
    assert r.status_code < 500
    await site("GET", "/apps")


async def test_keys_in_plain_places(site: Site, notes: FakeApp) -> None:
    """A key typed where it doesn't belong isn't repeated by the log, the activity list or the answer."""
    agent = await site.agent("full")
    secret = "hunter2-hunter2-hunter2"
    said = [await agent.call("plugway.update_app", app="notes", url=f"http://fake/notes/mcp?api_key={secret}"),
            await agent.call("plugway.add_app", name="X", url=f"http://me:{secret}@fake/notes/mcp"),
            await agent.call("plugway.update_app", app="notes", key=[secret]),
            await agent.call("plugway.add_app", name="X", url="http://fake/nobody/mcp", key={"a": secret})]
    for path in ("/calls", "/calls/1", "/calls/2", "/calls/3", "/calls/4", "/activity", "/approvals?status=all", "/apps"):
        said.append(json.dumps(await site("GET", path)))
    assert secret not in "\n".join(said)


async def test_a_secret_argument_of_a_command(site: Site) -> None:
    """--token abc is a secret even where the command itself prints it."""
    site.core.redactor.know(77, [])
    app: dict[str, Any] = {"id": 77, "secret": None, "env": None, "args": json.dumps(["--token", "abcdef-secret", "--api-key=ghijkl-secret", "-y", "@acme/server"])}
    site.core.apps._keep(app)
    try:
        said = site.core.redactor.scrub("bad token abcdef-secret or ghijkl-secret for @acme/server")
        assert "abcdef" not in said and "ghijkl" not in said and "@acme/server" in said
    finally:
        del site.core.apps.rows[77]


async def test_guessing_passwords_by_many_names(tmp_path: Any) -> None:
    """The list of recent wrong attempts doesn't grow without end, and a clock set back locks nobody out for long."""
    from plugway.auth import Throttle
    from plugway.db import TooMany
    now = [1_000_000.0]
    t = Throttle(lambda: now[0])
    for n in range(30_000):
        t.attempt(f"{n}@example.com")
    assert len(t._tries) <= 20_000
    for _ in range(5):
        t.attempt("me")
    with pytest.raises(TooMany):
        t.attempt("me")
    now[0] -= 86_400
    t.attempt("me")


async def test_a_flood_of_sign_ins(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    """Passwords are slow to check on purpose. Meanwhile the web app still loads, and the queue has an end."""
    from plugway import auth

    def slow(*a: Any, **k: Any) -> bytes:
        time.sleep(0.1)
        return b"x" * 32
    monkeypatch.setattr(auth.hashlib, "scrypt", slow)
    flood = [asyncio.create_task(site.http.post(API + "/auth/login", json={"email": f"{n}@example.com", "password": "wrong-password"})) for n in range(80)]
    await asyncio.sleep(0.05)
    began = time.monotonic()
    assert (await site.http.get("/app/")).status_code == 200
    took = time.monotonic() - began
    codes = {(await t).status_code for t in flood}
    assert took < 1 and codes == {401, 429}, (took, codes)


async def test_hang_ups_leave_nothing_behind(site: Site, notes: FakeApp) -> None:
    end = asyncio.Event()

    async def slow(args: dict[str, Any]) -> str:
        await end.wait()
        return "done"

    agent = await site.agent()
    await agent.call("notes.read_note", id="1")
    before = len(asyncio.all_tasks())
    notes.answers["read_note"] = slow
    calls = [asyncio.create_task(agent.call("notes.read_note", id=str(n))) for n in range(30)]
    async with asyncio.timeout(5):
        while len(notes.calls) < 31:
            await asyncio.sleep(0.01)
    for call in calls:
        call.cancel()
    await asyncio.gather(*calls, return_exceptions=True)
    async with asyncio.timeout(5):
        while site.core.mcp.running or notes.cancelled < 30:
            await asyncio.sleep(0.01)
        end.set()                       # the app's own work ends too; what is left then is Plugway's
        while len(asyncio.all_tasks()) > before + 2:
            await asyncio.sleep(0.01)
    assert not site.core.control.calls.get(site.core.apps.get("notes")["id"])
    notes.answers.clear()
    assert await agent.call("notes.read_note", id="1") == "read_note ran"
