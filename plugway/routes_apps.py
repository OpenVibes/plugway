"""Apps, the trash and the catalogue."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Query
from pydantic import Field

from .api import Body, C, app_for
from .catalog import address
from .deps import Person, Who
from .routes_tools import tool_counts, tools_out

router = APIRouter(tags=["apps"])


class AppFields(Body):
    name: str | None = Field(None, max_length=200)
    about: str | None = None
    color: str | None = None
    note: str | None = None
    transport: Literal["http", "stdio"] | None = None
    url: str | None = Field(None, max_length=2000)
    auth: Literal["bearer", "header", "none"] | None = None
    header_name: str | None = None
    key: str | None = Field(None, max_length=8000)
    command: str | None = Field(None, max_length=1000)
    args: list[str] | None = Field(None, max_length=100)
    env: dict[str, str] | None = None
    mode: Literal["always", "on_demand", "off", "disconnected"] | None = None
    unit: str | None = None
    outside_use: bool | None = None
    outside_note: str | None = None
    force: bool = False


class NewApp(AppFields):
    slug: str | None = None
    confirm: bool = False


class ChangeApp(AppFields):
    wake_rule: Literal["auto", "ask"] | None = None
    idle_minutes: int | None = None
    confirm: bool = False


class Power(Body):
    on: bool
    confirm: bool = False


@router.get("/apps")
async def apps(c: C, who: Who, from_: str | None = Query(None, alias="from"), to: str | None = None) -> dict[str, Any]:
    rows, counts = c.apps.all(), c.calls.day_counts()
    if from_ is not None or to is not None:
        lo, hi = c.changes.bounds(from_, to)
        rows = [a for a in rows if (lo is None or a["created_at"] >= lo) and (hi is None or a["created_at"] < hi)]
    out = [app_for(c, a, who, counts) for a in rows]
    states = [a["state"] for a in out]
    through = c.agents.costs(c.profiles.view())["total"]
    return {"apps": out, "totals": {
        "apps": len(out), "on": sum(s in ("on", "waking") for s in states), **{s: states.count(s) for s in ("asleep", "off", "down", "disconnected")},
        "tools": sum(a["tools"] for a in out), "tokens_direct": sum(a["tokens_direct"] for a in out if a["mode"] != "disconnected"),
        "tokens_through": through}}


@router.post("/apps/test")
async def test(body: NewApp, c: C, who: Who) -> dict[str, Any]:
    return await c.ops.test(body.given(), who)


@router.post("/apps")
async def add(body: NewApp, c: C, who: Who) -> dict[str, Any]:
    return {"app": app_for(c, await c.ops.add(body.given(), who), who)}


@router.get("/apps/{app}")
async def one(app: str, c: C, who: Who, schema: bool = False) -> dict[str, Any]:
    counts = await tool_counts(c)
    row = c.apps.get(app)
    return {"app": app_for(c, row, who), "guide": row["guide"], "tools": tools_out(c.profiles.view(), c.apps.tools(row["id"]), counts, schema)}


@router.patch("/apps/{app}")
async def change(app: str, body: ChangeApp, c: C, who: Who) -> dict[str, Any]:
    return {"app": app_for(c, await c.ops.change(app, body.given(), who), who)}


@router.delete("/apps/{app}")
async def remove(app: str, c: C, who: Who) -> dict[str, Any]:
    await c.ops.remove(app, who)
    return {"ok": True}


@router.post("/apps/{app}/refresh")
async def refresh(app: str, c: C, who: Who) -> dict[str, Any]:
    row, added, removed = await c.ops.refresh(app, who)
    return {"app": app_for(c, row, who), "added": added, "removed": removed}


@router.post("/apps/{app}/connect")
async def connect(app: str, c: C, who: Who) -> dict[str, Any]:
    return {"app": app_for(c, await c.ops.connect(app, who), who)}


@router.post("/apps/{app}/disconnect")
async def disconnect(app: str, c: C, who: Who) -> dict[str, Any]:
    return {"app": app_for(c, await c.ops.disconnect(app, who), who)}


@router.post("/apps/{app}/power")
async def power(app: str, body: Power, c: C, who: Who) -> dict[str, Any]:
    return {"app": app_for(c, await c.ops.power(app, body.on, body.confirm, who), who)}


@router.get("/trash")
async def trash(c: C, who: Who) -> dict[str, Any]:
    return {"apps": c.ops.trash_out()}


@router.post("/trash/{app_id}/restore")
async def restore(app_id: int, c: C, who: Who) -> dict[str, Any]:
    return {"app": app_for(c, await c.ops.restore(app_id, who), who)}


@router.delete("/trash/{app_id}")
async def purge(app_id: int, c: C, who: Person) -> dict[str, Any]:
    c.ops.purge(app_id, who)
    return {"ok": True}


@router.get("/catalog")
async def catalog(c: C, who: Who) -> dict[str, Any]:
    rows = c.apps.all()
    return {"apps": await c.catalog.list({address(a["url"]) for a in rows if a["url"]}, {a["slug"] for a in rows})}
