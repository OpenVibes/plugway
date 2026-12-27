"""Accounts, sessions and keys."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Request, Response

from . import __version__
from .api import Body, C
from .auth import SESSION_DAYS
from .db import iso
from .deps import COOKIE, Person

router = APIRouter(tags=["account"])


class Register(Body):
    email: str
    password: str
    name: str = ""
    device: str = ""


class Login(Body):
    email: str
    password: str
    device: str = ""


class Password(Body):
    current: str
    new: str


class NewKey(Body):
    name: str
    scope: Literal["agent", "full", "read"] = "agent"
    profile_id: int | None = None


class ChangeKey(Body):
    name: str | None = None
    profile_id: int | None = None


def _signed_in(c: C, request: Request, response: Response, user: dict[str, Any], device: str) -> dict[str, Any]:
    token = c.auth.open_session(user["id"], device or request.headers.get("user-agent", "")[:80])
    secure = c.settings.public_url.startswith("https://") and request.url.hostname in c.settings.public_url
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="strict", secure=secure, path="/")
    return {"token": token, "user": c.auth.user_out(user)}


@router.get("/auth/state")
async def state(c: C) -> dict[str, Any]:
    return {"needs_owner": not c.auth.has_users(), "registration_open": c.auth.registration_open(), "version": __version__}


@router.post("/auth/register")
async def register(body: Register, c: C, request: Request, response: Response) -> dict[str, Any]:
    user = await c.auth.in_turn(lambda: c.auth.register(body.email, body.password, body.name))
    return _signed_in(c, request, response, user, body.device)


@router.post("/auth/login")
async def login(body: Login, c: C, request: Request, response: Response) -> dict[str, Any]:
    user = await c.auth.in_turn(lambda: c.auth.login(body.email, body.password))
    return _signed_in(c, request, response, user, body.device)


@router.post("/auth/password")
async def password(body: Password, c: C, who: Person) -> dict[str, Any]:
    await c.auth.in_turn(lambda: c.auth.change_password(who.user_id or 0, body.current, body.new, who.session_id))
    return {"ok": True}


@router.post("/auth/logout")
async def logout(c: C, who: Person, response: Response) -> dict[str, Any]:
    c.auth.close_session(who.session_id or 0)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.post("/auth/logout-all")
async def logout_all(c: C, who: Person, response: Response) -> dict[str, Any]:
    c.auth.close_sessions(who.user_id or 0)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/auth/me")
async def me(c: C, who: Person) -> dict[str, Any]:
    return {"user": c.auth.user_out(c.db.one("SELECT * FROM users WHERE id=?", (who.user_id,)) or {})}


# -------------------------------------------------------------------- keys

def key_out(c: C, k: dict[str, Any], calls: dict[int, int]) -> dict[str, Any]:
    return {"id": k["id"], "name": k["name"], "scope": k["scope"], "profile_id": k["profile_id"],
            "profile_name": c.profiles.row(k["profile_id"])["name"], "prefix": k["prefix"], "created_at": iso(k["created_at"]),
            "last_used_at": iso(k["last_used_at"]), "last_agent": k["last_agent"], "calls_24h": calls.get(k["id"], 0)}


@router.get("/keys")
async def keys(c: C, who: Person) -> dict[str, Any]:
    calls = c.calls.key_counts()
    return {"keys": [key_out(c, k, calls) for k in c.db.q("SELECT * FROM keys ORDER BY id DESC")]}


@router.post("/keys")
async def make_key(body: NewKey, c: C, who: Person) -> dict[str, Any]:
    with c.db.tx():
        raw, key = c.auth.make_key(who.user_id or 0, body.name, body.scope, body.profile_id)
        c.activity.add(
            who, f"Made the key {key['name']} ({key['scope']}).",
            kind="plugway.key.created", obj=f"key:{key['id']}", title=key["name"],
        )
        c.db.after(lambda: c.bus.publish("profiles"))
    return {"key": key_out(c, key, {}), "token": raw}


@router.patch("/keys/{key_id}")
async def change_key(key_id: int, body: ChangeKey, c: C, who: Person) -> dict[str, Any]:
    old = c.auth.key(key_id)
    with c.db.tx():
        key = c.auth.change_key(key_id, body.name, body.profile_id)
        if key["profile_id"] != old["profile_id"]:
            c.approvals.expire("key_id=?", key_id)          # they were asked under the old profile's rules
            c.activity.add(
                who, f"The key {key['name']} now uses the profile {c.profiles.row(key['profile_id'])['name']}.",
                kind="plugway.key.updated", obj=f"key:{key['id']}", title=key["name"],
            )
        elif key["name"] != old["name"]:
            c.activity.add(
                who, f"Renamed the key {old['name']} to {key['name']}.",
                kind="plugway.key.updated", obj=f"key:{key['id']}", title=key["name"],
            )
        c.db.after(lambda: c.bus.publish("profiles"))
    return {"key": key_out(c, key, c.calls.key_counts())}


@router.delete("/keys/{key_id}")
async def revoke_key(key_id: int, c: C, who: Person) -> dict[str, Any]:
    await c.revoke_key(key_id, who)
    c.bus.publish("profiles")
    return {"ok": True}
