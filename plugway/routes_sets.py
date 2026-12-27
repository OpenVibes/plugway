"""Task sets."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from .api import Body, C
from .deps import Who

router = APIRouter(tags=["sets"])


class Fields(Body):
    name: str | None = None
    apps: list[str] | None = None
    idle_minutes: int | None = None


class Switch(Body):
    on: bool


@router.get("/sets")
async def sets(c: C, who: Who, from_: str | None = Query(None, alias="from"), to: str | None = None) -> dict[str, Any]:
    lo, hi = c.changes.bounds(from_, to)
    return {"sets": c.sets.list(lo, hi)}


@router.post("/sets")
async def create(body: Fields, c: C, who: Who) -> dict[str, Any]:
    return {"set": c.sets.out(c.sets.create(body.given(), who))}


@router.patch("/sets/{set_id}")
async def change(set_id: int, body: Fields, c: C, who: Who) -> dict[str, Any]:
    return {"set": c.sets.out(c.sets.change(set_id, body.given(), who))}


@router.delete("/sets/{set_id}")
async def delete(set_id: int, c: C, who: Who) -> dict[str, Any]:
    c.sets.delete(set_id, who)
    return {"ok": True}


@router.post("/sets/{set_id}/switch")
async def switch(set_id: int, body: Switch, c: C, who: Who) -> dict[str, Any]:
    return {"set": c.sets.out(c.sets.switch(set_id, body.on, who))}
