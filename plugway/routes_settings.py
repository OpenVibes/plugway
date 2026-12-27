"""Limits, and the links to other apps (trying a link is in routes_links.py)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from . import __version__
from .api import Body, C
from .db import Invalid
from .deps import Who

router = APIRouter(tags=["settings"])


class Link(Body):
    url: str | None = None
    key: str | None = None
    on: bool | None = None


class Links(Body):
    pingmail: Link | None = None
    webyard: Link | None = None


class Change(Body):
    answer_limit: int | None = None
    ask_wait_s: int | None = None
    call_timeout_s: int | None = None
    wake_timeout_s: int | None = None
    log_days: int | None = None
    links: Links | None = None


async def _out(c: C) -> dict[str, Any]:
    return {**c.prefs.limits(), "public_url": c.settings.public_url, "timezone": c.settings.tz, "version": __version__,
            "helper": await c.control.helper_status(), "tray": await c.tray.status(), "links": c.prefs.links_out()}


@router.get("/settings")
async def settings(c: C, who: Who) -> dict[str, Any]:
    return await _out(c)


@router.patch("/settings")
async def change(body: Change, c: C, who: Who) -> dict[str, Any]:
    new = {k: v for k, v in body.given().items() if v is not None}
    links = new.pop("links", {})
    if links:
        who.need_person("change the links to other apps, because a linked app may answer approvals")
    changed = [*new, *(name for name, link in links.items() if link)]
    try:
        with c.db.tx():
            c.prefs.set_limits(new)
            for name, link in links.items():
                if link:
                    c.prefs.set_link(name, **link)
            if changed:
                c.activity.add(
                    who, f"Changed the settings ({', '.join(changed)}).",
                    kind="plugway.settings.updated", obj="", title="Settings",
                )
    except BaseException:
        c.prefs.reload()
        raise
    if links:
        c.links.changed()
    return await _out(c)
