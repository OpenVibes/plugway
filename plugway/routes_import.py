"""Import: the reports of `plugway scan`, and plugging in what a person picks. The report holds real keys, so nothing here
may log a body."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from .addresses import host_of
from .api import Body, C, app_for
from .deps import Person, Who

router = APIRouter(tags=["import"])


class Entry(Body):
    name: str = Field(min_length=1)
    transport: Literal["http", "sse", "stdio"]
    url: str = ""
    command: str = ""
    args: list[str] = []
    env: dict[str, str] = {}
    auth: Literal["bearer", "header", "none"] = "none"
    header_name: str = ""
    key: str = ""
    has_key: bool = False
    why: str = ""
    disabled: bool = False
    project: str = ""


class Agent(Body):
    agent: str
    path: str = ""
    entries: list[Entry] = []


class Report(Body):
    name: str
    os: str = ""
    agents: list[Agent] = []


class Pick(Body):
    agent: str
    name: str


class Picks(Body):
    entries: list[Pick] = Field(max_length=500)


def reached_by(request: Request) -> str:
    """The name this request used for the server, which the entries it reports may use as well."""
    return host_of(f"http://{request.headers.get('host', '')}")


Reached = Annotated[str, Depends(reached_by)]


@router.get("/import")
async def machines(c: C, who: Who, host: Reached) -> dict[str, Any]:
    return {"machines": c.importer.list(host)}


@router.post("/import/report")
async def report(body: Report, c: C, who: Who, host: Reached) -> dict[str, Any]:
    row = c.importer.report(body.name, body.os, [a.model_dump() for a in body.agents])
    return {"machine": c.importer.out(row, host)}


@router.post("/import/{machine_id}/add")
async def add(machine_id: int, body: Picks, c: C, who: Person, host: Reached) -> dict[str, Any]:
    added, skipped = await c.importer.add(machine_id, [(e.agent, e.name) for e in body.entries], who, host)
    return {"added": [app_for(c, a, who) for a in added], "skipped": skipped}


@router.delete("/import/{machine_id}")
async def forget(machine_id: int, c: C, who: Who) -> dict[str, Any]:
    c.importer.delete(machine_id)
    return {"ok": True}
