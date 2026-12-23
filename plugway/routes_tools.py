"""Tools with their rules, profiles, and the instructions agents get."""

from __future__ import annotations

import asyncio
from typing import Any, Iterable, Literal

from fastapi import APIRouter

from .api import Body, C
from .apps import Tool
from .db import iso, jload
from .deps import Who
from .names import BUILTIN_APP
from .profiles import View

router = APIRouter(tags=["tools"])
Counts = dict[tuple[int, str], dict[str, Any]]          # (app id, tool) → what the log says about it


def _args(schema: dict[str, Any]) -> list[dict[str, Any]]:
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    required = schema.get("required") if isinstance(schema.get("required"), list) else []
    return [{"name": k, "type": _type(p), "required": k in required, "description": str(p.get("description") or "")}
            for k, p in props.items() if isinstance(p, dict)]


def _type(p: dict[str, Any], depth: int = 0) -> str:
    """One word or two for a JSON Schema type: string, integer[], a | b."""
    if depth > 5:
        return "any"
    if isinstance(p.get("enum"), list):
        return " | ".join(str(v) for v in p["enum"][:8])
    if isinstance(options := p.get("anyOf") or p.get("oneOf"), list):
        return " | ".join(dict.fromkeys(_type(o, depth + 1) for o in options if isinstance(o, dict) and o.get("type") != "null")) or "any"
    kind = p.get("type") or ("object" if "$ref" in p or "properties" in p else "any")
    if isinstance(kind, list):
        return " | ".join(str(k) for k in kind if k != "null")
    return f"{_type(p['items'], depth + 1)}[]" if kind == "array" and isinstance(p.get("items"), dict) else str(kind)


async def tool_counts(c: C) -> Counts:
    """Reads a month of the log, so in a thread. Ask for it before looking at apps, which may change meanwhile."""
    return await asyncio.to_thread(c.calls.tool_counts)


def tools_out(view: View, tools: Iterable[Tool], counts: Counts, schema: bool = False) -> list[dict[str, Any]]:
    pins = {(i, n) for i, n in jload(view.row["pins"], [])}
    out = []
    for t in tools:
        policy, where = view.policy(t)
        n = counts.get((t.app_id, t.name)) or {}
        out.append({"app": t.app, "name": t.name, "ref": t.ref, "title": t.title, "description": t.description, "args": _args(t.schema),
                    "kind": t.kind, "tokens": t.tokens, "policy": policy, "policy_from": where, "pinned": (t.app_id, t.name) in pins,
                    "calls_30d": n.get("calls", 0), "errors_30d": n.get("errors", 0), "last_called_at": iso(n.get("last_at")),
                    **({"schema": t.schema} if schema else {})})
    return out


@router.get("/tools")
async def tools(c: C, who: Who, profile: int | None = None, app: str = "", q: str = "", policy: Literal["", "allow", "ask", "block"] = "",
                kind: Literal["", "read", "write", "danger"] = "", schema: bool = False) -> dict[str, Any]:
    counts = await tool_counts(c)
    view = c.profiles.view(profile)
    if app == BUILTIN_APP["slug"]:
        found = list(c.policies.builtin.values())
    else:
        found = [t for a in ([c.apps.get(app)] if app else c.apps.connected()) for t in c.apps.tools(a["id"])]
    if q:
        words = q.lower().split()
        found = [t for t in found if all(w in f"{t.ref} {t.title} {t.description}".lower() for w in words)]
    if kind:
        found = [t for t in found if t.kind == kind]
    if policy:
        found = [t for t in found if view.policy(t)[0] == policy]
    return {"tools": tools_out(view, found, counts, schema), "total": len(found)}


class Rule(Body):
    ref: str
    policy: Literal["allow", "ask", "block"] | None


class Rules(Body):
    policies: list[Rule]


class ProfileFields(Body):
    name: str | None = None
    mode: Literal["compact", "direct"] | None = None
    apps: Literal["all"] | list[str] | None = None
    set_id: int | None = None
    read_only: bool | None = None
    wake: dict[str, Literal["auto", "ask"]] | None = None
    pins: list[str] | None = None


class NewProfile(ProfileFields):
    name: str


class Text(Body):
    text: str


@router.get("/profiles")
async def profiles(c: C, who: Who) -> dict[str, Any]:
    return {"profiles": c.profiles.list()}


@router.post("/profiles")
async def make_profile(body: NewProfile, c: C, who: Who) -> dict[str, Any]:
    return {"profile": c.profiles.out(c.profiles.create(body.given(), who))}


@router.patch("/profiles/{profile_id}")
async def change_profile(profile_id: int, body: ProfileFields, c: C, who: Who) -> dict[str, Any]:
    return {"profile": c.profiles.out(c.profiles.change(profile_id, body.given(), who))}


@router.delete("/profiles/{profile_id}")
async def delete_profile(profile_id: int, c: C, who: Who) -> dict[str, Any]:
    c.profiles.delete(profile_id, who)
    return {"ok": True}


@router.get("/profiles/{profile_id}/preview")
async def preview(profile_id: int, c: C, who: Who) -> dict[str, Any]:
    c.profiles.row(profile_id)
    return c.agents.preview(c.profiles.view(profile_id))


@router.put("/profiles/{profile_id}/policies")
async def set_policies(profile_id: int, body: Rules, c: C, who: Who) -> dict[str, Any]:
    changed = c.profiles.set_policies(profile_id, [(r.ref, r.policy) for r in body.policies], who)
    return {"profile": c.profiles.out(c.profiles.row(profile_id)), "changed": changed}


@router.get("/instructions")
async def instructions(c: C, who: Who) -> dict[str, Any]:
    return c.welcome.out()


@router.put("/instructions")
async def set_instructions(body: Text, c: C, who: Who) -> dict[str, Any]:
    return c.manage.save_instructions(who, body.text)
