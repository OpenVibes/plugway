"""Request dependencies. The guard has already checked the token; these say who it is and whether it's a person."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, Request

from .actor import Actor
from .auth import Auth
from .db import Unauthorized

COOKIE = "pws"
CSRF_HEADER = "x-plugway"


def read_token(headers: Any, cookies: dict[str, str]) -> tuple[str | None, bool]:
    """(token, came by cookie)."""
    h = headers.get("authorization") or ""
    if h[:7].lower() == "bearer ":
        return h[7:].strip(), False
    return cookies.get(COOKIE), True


def make_actor(auth: Auth, token: str | None, by_cookie: bool) -> Actor | None:
    got = auth.check(token)
    if not got:
        return None
    user, session, key = got
    if session:
        return Actor(Auth.user_out(user)["name"], "web" if by_cookie else "phone", person=True, user_id=user["id"],
                     session_id=session["id"])
    assert key is not None
    return Actor(key["name"], "cli", user_id=user["id"], key=key)


def actor(request: Request) -> Actor:
    who = getattr(request.state, "actor", None)
    if who is None:
        raise Unauthorized("Sign in first.")
    return who


def person(who: Annotated[Actor, Depends(actor)]) -> Actor:
    """The rule "only a person can say yes": a session from the web or phone app, never a key."""
    who.need_person("do this")
    return who


Who = Annotated[Actor, Depends(actor)]
Person = Annotated[Actor, Depends(person)]

