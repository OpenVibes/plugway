"""The short list of things a phone should hear about: approvals asked and answered, apps that went down or came back."""

from __future__ import annotations

import time
from typing import Any, Callable

from .db import DB, iso

KEEP_S = 7 * 86400


class Feed:
    def __init__(self, db: DB, clock: Callable[[], float] = time.time) -> None:
        self.db, self.clock = db, clock

    def add(self, kind: str, title: str, text: str, approval_id: int | None = None, app: str | None = None) -> None:
        self.db.insert("feed", {"at": self.clock(), "kind": kind, "title": title, "text": text[:300], "approval_id": approval_id, "app": app})

    def trouble(self, app: dict[str, Any], kind: str) -> None:
        text = (app["error"] or f"{app['name']} doesn't answer.") if kind == "down" else f"{app['name']} answers again."
        self.add(kind, f"{app['name']} is {'down' if kind == 'down' else 'back'}", text, app=app["slug"])

    def since(self, cursor: str | None, approval: Callable[[int], dict[str, Any] | None]) -> tuple[str, list[dict[str, Any]]]:
        last = self.db.val("SELECT seq FROM sqlite_sequence WHERE name='feed'", default=0)
        if cursor is None or not cursor.isdecimal() or len(cursor) > 18:
            return str(last), []
        rows = self.db.q("SELECT * FROM feed WHERE id>? ORDER BY id LIMIT 200", (min(int(cursor), last),))
        events = [{"id": r["id"], "at": iso(r["at"]), "kind": r["kind"], "title": r["title"], "text": r["text"],
                   "approval": approval(r["approval_id"]) if r["approval_id"] else None, "app": r["app"]} for r in rows]
        return str(rows[-1]["id"] if rows else last), events

    def prune(self) -> None:
        self.db.x("DELETE FROM feed WHERE at<?", (self.clock() - KEEP_S,))
