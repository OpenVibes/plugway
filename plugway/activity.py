"""What changed, by whom, and undoing it. Each kind of change registers a function that can put it back."""

from __future__ import annotations

import time
from typing import Any, Callable

from . import timewords
from .actor import Actor
from .bus import Bus
from .changes import actor_type_of, undo_meta
from .db import DB, Conflict, Invalid, NotFound, iso, jdump, jload

Undoer = Callable[[dict[str, Any], Actor], None]
CHANGED = "This was changed again since, so it can't be undone."


class Activity:
    def __init__(self, db: DB, bus: Bus, clock: Callable[[], float] = time.time, tz: str = "UTC") -> None:
        self.db, self.bus, self.clock, self.tz = db, bus, clock, tz
        self.undoers: dict[str, Undoer] = {}

    def add(
        self,
        who: Actor,
        text: str,
        app: str | None = None,
        undo: tuple[str, dict[str, Any]] | None = None,
        *,
        kind: str | None = None,
        obj: str | None = None,
        title: str | None = None,
    ) -> int:
        """`undo` is (the name of a registered undoer, what it needs to know)."""
        row: dict[str, Any] = {
            "at": self.clock(),
            "who": who.name,
            "via": "plugway" if who.via == "mail" else who.via,
            "text": text[:500],
            "app": app,
            "undo": jdump({"how": undo[0], **undo[1]}) if undo else None,
            "actor_type": actor_type_of(who),
        }
        if kind is not None:
            row["kind"] = kind
        if obj is not None:
            row["object"] = obj[:128]
        if title is not None:
            row["title"] = title[:128]
        aid = self.db.insert("activity", row)
        self.db.after(lambda: self.bus.publish("settings"))
        return aid

    def undo(self, item_id: int, who: Actor) -> dict[str, Any]:
        item = self.db.one("SELECT * FROM activity WHERE id=?", (item_id,))
        if not item:
            raise NotFound("There is no such change.")
        if item["undone"]:
            raise Conflict("This was already undone.")
        plan = jload(item["undo"])
        if not plan or plan["how"] not in self.undoers:
            raise Conflict("This can't be undone.")
        with self.db.tx():
            self.undoers[plan["how"]](plan, who)
            self.db.update("activity", item_id, {"undone": 1})
            kind, obj, title = undo_meta(item, plan, self.db)
            self.add(who, f"Undid: {item['text']}", item["app"], kind=kind, obj=obj, title=title)
        return self.out({**item, "undone": 1})

    def list(
        self,
        before: int | None = None,
        limit: int = 50,
        from_s: str | None = None,
        to_s: str | None = None,
    ) -> dict[str, Any]:
        where, args = ["id<?"], [before or 1 << 62]
        if from_s is not None or to_s is not None:
            try:
                lo, hi = timewords.span(from_s, to_s, timewords.zone(self.tz), self.clock())
            except timewords.BadTime as e:
                raise Invalid(str(e)) from None
            if lo is not None:
                where.append("at>=?")
                args.append(lo)
            if hi is not None:
                where.append("at<?")
                args.append(hi)
        rows = self.db.q(f"SELECT * FROM activity WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", (*args, limit + 1))
        return {"items": [self.out(r) for r in rows[:limit]], "next_before": rows[limit - 1]["id"] if len(rows) > limit else None}

    @staticmethod
    def out(r: dict[str, Any]) -> dict[str, Any]:
        return {"id": r["id"], "at": iso(r["at"]), "who": r["who"], "via": r["via"], "text": r["text"], "app": r["app"],
                "undoable": bool(r["undo"]) and not r["undone"], "undone": bool(r["undone"])}
