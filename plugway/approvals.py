"""Questions for the person: may this agent make this call, or wake this app?

An agent's call waits a while for the answer. If the person answers later, the same call made again finds it: `once`
covers that same call (key, tool and exact arguments) one time within ten minutes, `hour` covers the tool for that key
for an hour, `always` changes the profile's rule. A no is remembered for ten minutes, so asking again doesn't nag. All of
it counts only while the key has the profile it was asked with."""

from __future__ import annotations

import asyncio
import time
from typing import Any, Callable

from .actor import Actor
from .bus import Bus
from .db import DB, Conflict, Invalid, NotFound, iso, jdump, jload
from .feed import Feed
from .foreign import as_line, in_plain_sight
from .secret import Redactor, Vault

DECISIONS = ("once", "hour", "always", "deny")
ONCE_S, HOUR_S = 600.0, 3600.0
SKEW_S = 60.0                   # an answer from further ahead than this was given before the clock was set back
OPEN_S = 2 * 3600.0             # how long a question waits for an answer
MOST_OPEN = 20                  # per key, so a confused agent can't bury the person in questions
ARGS_SHOWN = 2000


class TooManyOpen(Exception):
    pass


class Approvals:
    def __init__(self, db: DB, bus: Bus, feed: Feed, vault: Vault, redactor: Redactor, clock: Callable[[], float] = time.time) -> None:
        self.db, self.bus, self.feed, self.vault, self.redactor, self.clock = db, bus, feed, vault, redactor, clock
        self._events: dict[int, asyncio.Event] = {}
        self.on_always: Callable[[dict[str, Any], Actor], None] = lambda row, by: None        # may refuse by raising
        self.on_created: list[Callable[[dict[str, Any]], None]] = []
        self.on_decided: list[Callable[[dict[str, Any]], None]] = []

    # ---------------------------------------------------------------- the agent's side

    def standing(self, kind: str, key_id: int, profile_id: int, app_id: int, tool: str | None, mark: str,
                 once_only: bool = False) -> dict[str, Any] | None:
        """The answer (or the open question) that already covers this call."""
        self.expire()
        t = self.clock()
        rows = self.db.q("SELECT * FROM approvals WHERE key_id=? AND profile_id=? AND app_id=? AND kind=? AND tool IS ? AND status!='expired' "
                         "AND (status='pending' OR decided_at BETWEEN ? AND ?) ORDER BY id DESC LIMIT 200",
                         (key_id, profile_id, app_id, kind, tool, t - HOUR_S, t + SKEW_S))
        if not once_only:
            for r in rows:
                if r["decision"] == "hour":
                    return r
        for r in rows:
            if r["args_mark"] == mark:
                fresh = r["status"] == "pending" or t - r["decided_at"] < ONCE_S
                if fresh and (r["status"] in ("pending", "denied") or (r["decision"] in ("once", "always") and not r["used"])):
                    return r
        return None

    def ask(self, *, kind: str, app: dict[str, Any], tool: str | None, args: dict[str, Any], mark: str, reason: str, agent: str,
            key: dict[str, Any], profile: dict[str, Any], once_only: bool = False) -> dict[str, Any]:
        if self.db.val("SELECT COUNT(*) FROM approvals WHERE key_id=? AND status='pending'", (key["id"],), 0) >= MOST_OPEN:
            raise TooManyOpen
        t = self.clock()
        shown = self.redactor.hide(args)
        aid = self.db.insert("approvals", {
            "kind": kind, "app_id": app["id"], "app_slug": app["slug"], "app_name": app["name"], "app_color": app["color"], "tool": tool,
            "args": jdump(shown), "args_mark": mark, "once_only": int(once_only), "reason": as_line(self.redactor.scrub(reason), 300),
            "agent": agent, "key_id": key["id"], "key_name": key["name"], "profile_id": profile["id"], "profile_name": profile["name"],
            "created_at": t, "expires_at": t + OPEN_S})
        row = self.get(aid)
        what = f"use {app['name']} {tool}" if kind == "tool" else f"wake {app['name']}"
        self.feed.add("approval", f"{key['name']} wants to {what}", row["reason"], aid, app["slug"])
        self._tell(row)
        for f in self.on_created:
            f(row)
        return row

    async def wait(self, aid: int, seconds: float) -> dict[str, Any]:
        """The row once it is answered, or as it is after `seconds`."""
        event = self._events.setdefault(aid, asyncio.Event())
        if self.get(aid)["status"] == "pending" and seconds > 0:
            try:
                await asyncio.wait_for(event.wait(), seconds)
            except TimeoutError:
                pass
        return self.get(aid)

    def use(self, row: dict[str, Any]) -> bool:
        """Spends a `once`. False when another call was faster."""
        if row["decision"] == "hour":
            self.db.x("UPDATE approvals SET used=1 WHERE id=?", (row["id"],))
            return True
        return self.db.x("UPDATE approvals SET used=1 WHERE id=? AND used=0", (row["id"],)).rowcount == 1

    # ---------------------------------------------------------------- the person's side

    def decide(self, aid: int, decision: str, by: Actor) -> dict[str, Any]:
        """`by.via` is web, phone or mail; the caller has made sure it's a person."""
        if decision not in DECISIONS:
            raise Invalid("Answer with once, hour, always or deny.")
        self.expire()
        row = self.get(aid)
        if decision != "deny" and row["once_only"]:
            decision = "once"
        t = self.clock()
        with self.db.tx():
            done = self.db.x("UPDATE approvals SET status=?, decision=?, decided_at=?, decided_by=?, expires_at=? WHERE id=? AND status='pending'",
                             ("denied" if decision == "deny" else "allowed", None if decision == "deny" else decision, t, by.via,
                              t + (HOUR_S if decision == "hour" else ONCE_S), aid)).rowcount
            if not done:
                raise Conflict(f"This was already answered ({row['status']})." if row["status"] != "expired"
                               else "This question has expired. The agent has to ask again.")
            if decision == "always":
                self.on_always(row, by)
        row = self.get(aid)
        self.feed.add("answered", f"{row['app_name']}: {row['status']}", f"{row['key_name']}, {row['tool'] or 'wake'}", aid, row["app_slug"])
        self._answered(row)
        for f in self.on_decided:
            f(row)
        return row

    def expire(self, where: str = "expires_at<?", *args: Any) -> None:
        """Closes open questions nobody can or needs to answer any more (by default the old ones)."""
        for r in self.db.q(f"SELECT id FROM approvals WHERE status='pending' AND {where}", args or (self.clock(),)):
            self.db.x("UPDATE approvals SET status='expired' WHERE id=? AND status='pending'", (r["id"],))
            self._answered(self.get(r["id"]))

    def _answered(self, row: dict[str, Any]) -> None:
        if event := self._events.pop(row["id"], None):
            event.set()
        self._tell(row)

    def _tell(self, row: dict[str, Any]) -> None:
        self.bus.publish("approval", {"approval": self.out(row), "pending": self.pending()})

    # ---------------------------------------------------------------- reading

    def get(self, aid: int) -> dict[str, Any]:
        r = self.db.one("SELECT * FROM approvals WHERE id=?", (aid,))
        if not r:
            raise NotFound("There is no such approval.")
        return r

    def find(self, aid: int) -> dict[str, Any] | None:
        r = self.db.one("SELECT * FROM approvals WHERE id=?", (aid,))
        return self.out(r) if r else None

    def pending(self) -> int:
        return self.db.val("SELECT COUNT(*) FROM approvals WHERE status='pending'", default=0)

    def list(self, status: str = "pending", before: int | None = None, limit: int = 50) -> list[dict[str, Any]]:
        self.expire()
        only = "status='pending' AND " if status == "pending" else ""
        return [self.out(r) for r in self.db.q(
            f"SELECT * FROM approvals WHERE {only}id<? ORDER BY id DESC LIMIT ?", (before or 1 << 62, limit))]

    def prune(self, days: int) -> None:
        self.db.x("DELETE FROM approvals WHERE status!='pending' AND created_at<?", (self.clock() - days * 86400,))

    @staticmethod
    def out(r: dict[str, Any]) -> dict[str, Any]:
        return {"id": r["id"], "kind": r["kind"], "status": r["status"],
                "app": {"slug": r["app_slug"], "name": r["app_name"], "color": r["app_color"]}, "tool": r["tool"],
                "args": in_plain_sight(jload(r["args"], {}), ARGS_SHOWN), "reason": r["reason"], "agent": r["agent"],
                "key": {"id": r["key_id"], "name": r["key_name"]} if r["key_id"] else None,
                "profile": {"id": r["profile_id"], "name": r["profile_name"]},
                "created_at": iso(r["created_at"]), "expires_at": iso(r["expires_at"]), "decided_at": iso(r["decided_at"]),
                "decided_by": r["decided_by"], "decision": r["decision"], "used": bool(r["used"])}
