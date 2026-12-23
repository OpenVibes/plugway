"""The same server plugged in twice has two sets of rules, so a key could go around one of them by the other. A person may
do it; a key has to ask."""

from __future__ import annotations

import posixpath
from typing import Any, Iterable
from urllib.parse import unquote

from .actor import Actor
from .addresses import place
from .apps import Apps

App = dict[str, Any]


def _door(url: str, here: Iterable[str]) -> tuple[str, int, str] | None:
    """Host, port and path as a server reads them: queries, doubled slashes, %-codes and case don't make another address."""
    p = place(url, here)
    return p and (p[0].rstrip("."), p[1], posixpath.normpath("/" + unquote(p[2]).lower().strip("/")))


def by_fields(new: dict[str, Any], apps: Apps, app_id: int, here: Iterable[str], who: Actor) -> None:
    """Before anything is asked: another app's address or power unit."""
    others = [a for a in apps.all() if a["id"] != app_id]
    door = _door(new.get("url") or "", here)
    if door and (twin := next((a for a in others if a["transport"] == "http" and _door(a["url"], here) == door), None)):
        who.need_person(f"use the address of {twin['name']} for another app", askable=True)
    if new.get("unit") and (twin := next((a for a in others if a["unit"] == new["unit"]), None)):
        who.need_person(f"use the power unit of {twin['name']} for another app", askable=True)


def by_answer(reading: dict[str, Any], apps: Apps, app_id: int, who: Actor) -> None:
    """A server that is reached by another name of its host gives itself away by what it answers."""
    tools, server = {t["name"] for t in reading["tools"]}, f"{reading['server']} {reading['version']}".strip()
    for a in apps.all():
        if tools and a["id"] != app_id and a["server"].startswith(server) and {t.name for t in apps.tools(a["id"])} == tools:
            who.need_person(f"plug in what looks like {a['name']} a second time", askable=True)
