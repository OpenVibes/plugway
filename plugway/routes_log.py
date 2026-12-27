"""Approvals, calls, usage, activity, the phone's feed and live events."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from .api import Before, Body, C, Limit
from .apps import for_key
from .deps import Person, Who
from .usage import usage

router = APIRouter(tags=["log"])


class Decision(Body):
    decision: Literal["once", "hour", "always", "deny"]


@router.get("/approvals")
async def approvals(c: C, who: Who, status: Literal["pending", "all"] = "pending", before: Before = None, limit: Limit = 50) -> dict[str, Any]:
    return {"approvals": c.approvals.list(status, before, limit), "pending": c.approvals.pending()}


@router.post("/approvals/{approval_id}")
async def decide(approval_id: int, body: Decision, c: C, who: Person) -> dict[str, Any]:
    return {"approval": c.approvals.out(c.approvals.decide(approval_id, body.decision, who))}


@router.get("/calls")
async def calls(c: C, who: Who, app: str = "", tool: str = "", key: int | None = None, status: Literal["", "ok", "error", "refused", "waiting"] = "",
                q: str = "", before: Before = None, limit: Limit = 50,
                from_: str | None = Query(None, alias="from"), to: str | None = None) -> dict[str, Any]:
    # A search may read the whole log, so it doesn't run where every agent's call does.
    return await asyncio.to_thread(c.calls.list, app=app, tool=tool, key=key, status=status, q=q, before=before, limit=limit,
                                   from_s=from_, to_s=to)


@router.get("/calls/{call_id}")
async def call(call_id: int, c: C, who: Who) -> dict[str, Any]:
    return {"call": c.calls.get(call_id)}


@router.get("/usage")
async def usage_of(c: C, who: Who, days: int = Query(7, ge=1, le=30)) -> dict[str, Any]:
    return await usage(c.calls, c.apps, days, c.settings.tz)


@router.get("/changes")
async def changes(c: C, who: Who, from_: str | None = Query(None, alias="from"), to: str | None = None,
                  kinds: str | None = None, actor: str | None = None, limit: Limit = 50,
                  cursor: str | None = None) -> dict[str, Any]:
    return c.changes.list(from_s=from_, to_s=to, kinds=kinds, actor=actor, limit=limit, cursor=cursor)


@router.get("/activity")
async def activity(c: C, who: Who, before: Before = None, limit: Limit = 50,
                   from_: str | None = Query(None, alias="from"), to: str | None = None) -> dict[str, Any]:
    return c.activity.list(before, limit, from_s=from_, to_s=to)


@router.post("/activity/{item_id}/undo")
async def undo(item_id: int, c: C, who: Who) -> dict[str, Any]:
    return {"item": c.activity.undo(item_id, who)}


@router.get("/feed")
async def feed(c: C, who: Who, since: str | None = None) -> dict[str, Any]:
    c.approvals.expire()
    cursor, events = c.feed.since(since, c.approvals.find)
    return {"cursor": cursor, "pending": c.approvals.pending(), "events": events}


@router.get("/events")
async def events(c: C, who: Who) -> StreamingResponse:
    key_id = who.key["id"] if who.key else None

    def shape(name: str, data: dict[str, Any]) -> dict[str, Any]:
        return data if who.person or name != "app" else {"app": for_key(data["app"])}

    return StreamingResponse(c.bus.stream(lambda: c.auth.alive(who.session_id, key_id), shape), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
