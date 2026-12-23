"""Turns requests to /api/v1 away before anything else happens. Default deny: a new route is closed until its caller has a
session or a key with the right scope; what only a person may do is marked in the route itself (deps.Person)."""

from __future__ import annotations

import asyncio
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .deps import CSRF_HEADER, make_actor, read_token

API = "/api/v1/"
PUBLIC = {("GET", "/api/v1/health"), ("GET", "/api/v1/auth/state"), ("POST", "/api/v1/auth/login"), ("POST", "/api/v1/auth/register")}
BODY_LIMIT = 2 << 20
DRAIN_S = 5.0


async def drain(scope: Scope, receive: Receive) -> dict[str, str]:
    """Reads what a refused request still sends and throws it away; returns the headers its answer needs. A connection that
    is closed with unread data on it is reset, and the caller then sees an error instead of the answer."""
    size = Request(scope).headers.get("content-length", "")
    if size.isdigit() and int(size) > BODY_LIMIT:
        return {"Connection": "close"}
    seen, more = 0, True
    try:
        async with asyncio.timeout(DRAIN_S):
            while more and seen <= BODY_LIMIT:
                m = await receive()
                seen += len(m.get("body", b""))
                more = m.get("more_body", False)        # also ends when the caller has hung up
    except TimeoutError:
        pass
    return {"Connection": "close"} if more else {}


class Guard:
    def __init__(self, app: ASGIApp, state: Any) -> None:
        self.app, self.state = app, state

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith(API):
            no = self.refuse(Request(scope))
            if no:
                no.headers.update(await drain(scope, receive))
                await no(scope, receive, send)
                return
        await self.app(scope, receive, send)

    def refuse(self, r: Request) -> JSONResponse | None:
        def say(status: int, detail: str) -> JSONResponse:
            return JSONResponse({"detail": detail}, status_code=status)

        reading = r.method in ("GET", "HEAD")
        if (r.method, r.url.path) not in PUBLIC:
            token, by_cookie = read_token(r.headers, r.cookies)
            who = make_actor(self.state.auth, token, by_cookie)
            if who is None:
                return say(401, "Sign in first.")
            if who.key and who.key["scope"] == "agent":
                return say(403, "This key only works at /mcp. Make one with the scope full or read for this.")
            if who.key and who.key["scope"] == "read" and not reading:
                return say(403, "This key can only read.")
            if by_cookie and not reading and r.headers.get(CSRF_HEADER) != "1":
                return say(403, "Send the header X-Plugway: 1 with requests that change something.")
            r.state.actor = who
        if not reading:
            size = r.headers.get("content-length")
            if size is None and r.headers.get("transfer-encoding"):
                return say(411, "Send a Content-Length.")
            if size is not None and (not size.isdigit() or int(size) > BODY_LIMIT):
                return say(413, "That's larger than 2 MB.")
        return None
