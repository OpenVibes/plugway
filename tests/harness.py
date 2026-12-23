"""A whole Plugway in one event loop with fake apps behind it, and small helpers to be a person or an agent."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

import httpx
import pytest

from fake_mcp import FakeApp, Fakes, SocketServer, short_dir
from plugway import auth
from plugway.app import create_app
from plugway.config import Settings

API = "/api/v1"
EMAIL, PASSWORD = "you@example.com", "correct-horse-9"


@pytest.fixture(autouse=True, scope="session")
def quick_hashing() -> None:
    """Real scrypt with small numbers: a password check in a test needn't take a tenth of a second."""
    real = auth._scrypt
    auth._scrypt = lambda password, salt, n, r, p, size: real(password, salt, 2**4, r, p, size)


class Clock:
    def __init__(self) -> None:
        self.ahead = 0.0

    def __call__(self) -> float:
        return time.time() + self.ahead


class Agent:
    """An MCP client with one key."""

    def __init__(self, site: "Site", token: str, key: dict[str, Any]) -> None:
        self.site, self.token, self.key, self.session, self.n = site, token, key, "", 0

    async def rpc(self, method: str, params: dict[str, Any] | None = None, **headers: str) -> dict[str, Any]:
        self.n += 1
        r = await self.site.http.post("/mcp", json={"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}},
                                      headers={"Authorization": f"Bearer {self.token}", "Mcp-Session-Id": self.session, **headers})
        self.session = r.headers.get("mcp-session-id", self.session)
        assert r.status_code == 200, r.text
        return r.json()

    async def start(self, name: str = "claude-code", version: str = "2.1") -> dict[str, Any]:
        return (await self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": name, "version": version}}))["result"]

    async def tools(self) -> list[dict[str, Any]]:
        return (await self.rpc("tools/list"))["result"]["tools"]

    async def raw(self, name: str, **args: Any) -> dict[str, Any]:
        return (await self.rpc("tools/call", {"name": name, "arguments": args}))["result"]

    async def do(self, name: str, **args: Any) -> str:
        return "\n".join(c.get("text", f"[{c['type']}]") for c in (await self.raw(name, **args))["content"])

    async def call(self, ref: str, reason: str = "", **args: Any) -> str:
        return await self.do("call", tool=ref, arguments=args, reason=reason)


class Site:
    """The running server, driven over HTTP as a person (`site(...)`) or as agents."""

    def __init__(self, app: Any, http: httpx.AsyncClient, fakes: Fakes, clock: Clock) -> None:
        self.app, self.core, self.http, self.fakes, self.clock = app, app.state.core, http, fakes, clock
        self.token = ""

    async def __call__(self, method: str, path: str, body: Any = None, want: int = 200, token: str | None = None) -> Any:
        r = await self.http.request(method, API + path, json=body, headers={"Authorization": f"Bearer {self.token if token is None else token}"})
        assert r.status_code == want, f"{method} {path}: {r.status_code} {r.text[:400]}"
        return r.json()

    async def sign_up(self) -> None:
        got = await self("POST", "/auth/register", {"email": EMAIL, "password": PASSWORD, "name": "Maya"})
        self.token = got["token"]
        self.http.cookies.clear()

    async def plug(self, fake: FakeApp, **fields: Any) -> dict[str, Any]:
        body = {"name": fake.name.title(), "url": fake.url, **({"auth": "bearer", "key": fake.key} if fake.key else {}), **fields}
        return (await self("POST", "/apps", body))["app"]

    async def agent(self, scope: str = "agent", profile_id: int | None = None, name: str = "Agent") -> Agent:
        got = await self("POST", "/keys", {"name": name, "scope": scope, "profile_id": profile_id})
        return Agent(self, got["token"], got["key"])

    async def rule(self, ref: str, policy: str | None, profile: int = 1) -> None:
        await self("PUT", f"/profiles/{profile}/policies", {"policies": [{"ref": ref, "policy": policy}]})

    async def last_call(self) -> dict[str, Any]:
        return (await self("GET", "/calls?limit=1"))["calls"][0]


@asynccontextmanager
async def running(data: Path, fakes: Fakes, clock: Clock, **settings: Any) -> AsyncIterator[Site]:
    with short_dir() as folder:
        async with SocketServer(fakes, Path(folder) / "f.sock") as apps:
            st = Settings(data=data, **{"tray": "off", "power": "off", "background": False, **settings})
            app = create_app(st, clock=clock, http=apps.client())
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://plugway", timeout=30) as http:
                    yield Site(app, http, fakes, clock)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def fakes() -> Fakes:
    return Fakes()


@pytest.fixture
async def site(tmp_path: Path, fakes: Fakes, clock: Clock) -> AsyncIterator[Site]:
    """A signed-in person and a server without apps."""
    async with running(tmp_path / "data", fakes, clock) as s:
        await s.sign_up()
        yield s


@pytest.fixture
async def notes(site: Site, fakes: Fakes) -> FakeApp:
    """One app, plugged in."""
    fake = fakes.add("notes", key="notes-key-0123456789", guide="Your notes. Search before you write.")
    await site.plug(fake)
    return fake
