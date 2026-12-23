"""Accounts, sessions, keys, and who may use which route."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from plugway import __version__

from harness import API, EMAIL, PASSWORD, Clock, Site, running
from fake_mcp import FakeApp, Fakes

PUBLIC = {("GET", "/health"), ("GET", "/auth/state"), ("POST", "/auth/login"), ("POST", "/auth/register")}
PERSON_ONLY = {("POST", "/auth/password"), ("POST", "/auth/logout"), ("POST", "/auth/logout-all"), ("GET", "/auth/me"), ("GET", "/keys"), ("POST", "/keys"),
               ("PATCH", "/keys/{key_id}"), ("DELETE", "/keys/{key_id}"), ("POST", "/approvals/{approval_id}"), ("DELETE", "/trash/{app_id}"),
               ("POST", "/import/{machine_id}/add")}


async def test_first_account_is_the_owner_and_closes_sign_up(tmp_path: Path, fakes: Fakes, clock: Clock) -> None:
    async with running(tmp_path, fakes, clock) as s:
        assert (await s("GET", "/auth/state", token=""))["needs_owner"] is True
        assert "10 characters" in (await s("POST", "/auth/register", {"email": EMAIL, "password": "short"}, 400))["detail"]
        await s.sign_up()
        assert (await s("GET", "/auth/me"))["user"]["role"] == "owner"
        assert await s("GET", "/auth/state") == {"needs_owner": False, "registration_open": False, "version": __version__}
        await s("POST", "/auth/register", {"email": "maya@example.com", "password": PASSWORD}, 403)


async def test_open_registration_makes_members(tmp_path: Path, fakes: Fakes, clock: Clock) -> None:
    async with running(tmp_path, fakes, clock, registration="open") as s:
        await s.sign_up()
        got = await s("POST", "/auth/register", {"email": "Maya@example.com ", "password": PASSWORD})
        assert (got["user"]["role"], got["user"]["email"]) == ("member", "maya@example.com")
        await s("POST", "/auth/register", {"email": "maya@example.com", "password": PASSWORD}, 409)


async def test_wrong_passwords_are_throttled(site: Site, clock: Clock) -> None:
    for _ in range(5):
        await site("POST", "/auth/login", {"email": EMAIL, "password": "wrong"}, 401)
    await site("POST", "/auth/login", {"email": EMAIL, "password": PASSWORD}, 429)
    clock.ahead += 601
    await site("POST", "/auth/login", {"email": EMAIL, "password": PASSWORD})


async def test_password_change_ends_other_sessions(site: Site) -> None:
    other = (await site("POST", "/auth/login", {"email": EMAIL, "password": PASSWORD}))["token"]
    await site("POST", "/auth/password", {"current": "nope", "new": "another-horse-9"}, 401)
    await site("POST", "/auth/password", {"current": PASSWORD, "new": "another-horse-9"})
    await site("GET", "/auth/me")
    await site("GET", "/auth/me", token=other, want=401)


async def test_logout_all_keeps_keys(site: Site, notes: FakeApp) -> None:
    agent = await site.agent()
    await site("POST", "/auth/logout-all")
    await site("GET", "/apps", want=401)
    assert "search_notes" in await agent.do("find_tools", query="search notes")


async def test_sessions_slide_and_end(site: Site, clock: Clock) -> None:
    for _ in range(3):
        clock.ahead += 20 * 86400
        await site("GET", "/auth/me")
    clock.ahead += 31 * 86400
    await site("GET", "/auth/me", want=401)


async def test_cookie_needs_the_header(site: Site) -> None:
    r = await site.http.post(API + "/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert "HttpOnly" in r.headers["set-cookie"] and "samesite=strict" in r.headers["set-cookie"].lower()
    cookie = {"Cookie": f"pws={r.json()['token']}"}
    site.http.cookies.clear()
    assert (await site.http.get(API + "/apps", headers=cookie)).status_code == 200
    body = {"text": "Be brief."}
    assert (await site.http.put(API + "/instructions", json=body, headers=cookie)).status_code == 403
    assert (await site.http.put(API + "/instructions", json=body, headers={**cookie, "X-Plugway": "1"})).status_code == 200
    assert (await site("GET", "/activity"))["items"][0]["via"] == "web"


async def test_cookie_does_not_open_mcp(site: Site) -> None:
    r = await site.http.post("/mcp", json={}, headers={"Cookie": f"pws={site.token}"})
    assert r.status_code == 401
    assert (await site.http.post("/mcp", json={}, headers={"Authorization": f"Bearer {site.token}"})).status_code == 401


async def test_keys(site: Site) -> None:
    got = await site("POST", "/keys", {"name": "Laptop"})
    token, key = got["token"], got["key"]
    assert token.startswith("pwk_") and key["prefix"] == token[:8] and key["scope"] == "agent" and key["profile_name"] == "Everyday"
    assert token not in str(await site("GET", "/keys"))
    assert token not in str(site.core.db.q("SELECT * FROM keys"))
    renamed = await site("PATCH", f"/keys/{key['id']}", {"name": "Desk"})
    assert renamed["key"]["name"] == "Desk"
    await site("DELETE", f"/keys/{key['id']}")
    r = await site.http.post("/mcp", json={}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def routes(site: Site) -> list[tuple[str, str]]:
    paths = site.app.openapi()["paths"]
    return [(m.upper(), p.removeprefix(API)) for p, methods in paths.items() if p.startswith(API) for m in methods]


async def test_every_route_by_scope(site: Site) -> None:
    """From the app's own route table: a new route is covered the day it is added."""
    keys = {scope: (await site.agent(scope)).token for scope in ("agent", "read", "full")}
    seen = 0
    for method, path in routes(site):
        if (method, path) in PUBLIC or path == "/events":
            continue
        seen += 1
        url = API + re.sub(r"\{\w+\}", "999", path)
        got = {}
        for who, token in {"nobody": "", "wrong": "pwk_wrong", **keys}.items():
            got[who] = (await site.http.request(method, url, json={}, headers={"Authorization": f"Bearer {token}"} if token else {})).status_code
        assert (got["nobody"], got["wrong"], got["agent"]) == (401, 401, 403), (method, path, got)
        person_only = (method, path) in PERSON_ONLY
        assert (got["read"] == 403) == (method != "GET" or person_only), (method, path, got)
        if person_only:
            # 422: the body was looked at first, and nothing was done with it
            assert got["full"] in (403, 422), (method, path, got)
        elif method == "GET":
            assert got["full"] not in (401, 403), (method, path, got)
        if method == "GET" and "logout" not in path:
            status = (await site.http.request(method, url, headers={"Authorization": f"Bearer {site.token}"})).status_code
            assert status in (200, 404), (method, path, status)
    assert seen > 40


@pytest.mark.parametrize("path", ["/keys", "/approvals/1"])
async def test_person_only_with_a_right_body(site: Site, path: str) -> None:
    full = await site.agent("full")
    await site("POST", path, {"name": "x"} if path == "/keys" else {"decision": "once"}, 403, full.token)


async def test_mcp_by_scope(site: Site) -> None:
    for scope, status in (("agent", 200), ("full", 200), ("read", 403)):
        token = (await site.agent(scope)).token
        r = await site.http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == status


async def test_large_and_odd_bodies(site: Site) -> None:
    h = {"Authorization": f"Bearer {site.token}"}
    assert (await site.http.put(API + "/instructions", content=b"x" * (3 << 20), headers=h)).status_code == 413
    assert (await site.http.post(API + "/apps", json={"name": "x", "colour": "red"}, headers=h)).status_code == 422
