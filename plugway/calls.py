"""The call log: who called what, how long it took, how it ended. Answers are never kept, only their size."""

from __future__ import annotations

import time
from typing import Any, Callable

from . import timewords
from .bus import Bus
from .db import DB, Invalid, NotFound, iso, jdump, jload, like
from .secret import Redactor

ARGS_KEPT = 20_000
COUNTED_DAYS = 31           # calls older than log_days lose their details but are counted this long, for Usage


def one_line(args: dict[str, Any], limit: int = 160) -> str:
    text = ", ".join(f"{k}: {v if isinstance(v, str) else jdump(v)}" for k, v in args.items())
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


class Calls:
    def __init__(self, db: DB, bus: Bus, redactor: Redactor, clock: Callable[[], float] = time.time, tz: str = "UTC") -> None:
        self.db, self.bus, self.redactor, self.clock, self.tz = db, bus, redactor, clock, tz

    def add(self, *, at: float, agent: str, key: dict[str, Any] | None, app: dict[str, Any], tool: str, args: dict[str, Any], ms: int,
            chars: int = 0, status: str = "ok", message: str | None = None, note: str | None = None) -> int:
        kept = jdump(self.redactor.hide(args))
        if len(kept) > ARGS_KEPT:
            kept = jdump({"cut": kept[:ARGS_KEPT]})
        cid = self.db.insert("calls", {
            "at": at, "agent": agent, "key_id": key["id"] if key else None, "key_name": key["name"] if key else None, "app_id": app["id"],
            "app": app["slug"], "tool": tool, "args": kept, "ms": ms, "chars": chars, "status": status,
            "message": self.redactor.scrub(message)[:1000] if message else None, "note": note})
        self.bus.publish("call", {"call": self.out(self._row(cid))})
        return cid

    def _row(self, cid: int) -> dict[str, Any]:
        r = self.db.one("SELECT * FROM calls WHERE id=? AND cleared=0", (cid,))
        if not r:
            raise NotFound("There is no such call. It may be older than the log goes back.")
        return r

    def get(self, cid: int) -> dict[str, Any]:
        r = self._row(cid)
        return {**self.out(r), "args": jload(r["args"], {})}

    @staticmethod
    def out(r: dict[str, Any]) -> dict[str, Any]:
        return {"id": r["id"], "at": iso(r["at"]), "agent": r["agent"], "key": {"id": r["key_id"], "name": r["key_name"]} if r["key_id"] else None,
                "app": r["app"], "tool": r["tool"], "ref": f"{r['app']}.{r['tool']}", "args": one_line(jload(r["args"], {})), "ms": r["ms"],
                "chars": r["chars"], "status": r["status"], "message": r["message"], "note": r["note"]}

    def list(self, *, app: str = "", tool: str = "", key: int | None = None, status: str = "", q: str = "", before: int | None = None,
             limit: int = 50, from_s: str | None = None, to_s: str | None = None) -> dict[str, Any]:
        where, args = ["cleared=0", "id<?"], [before or 1 << 62]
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
        slug, dot, name = tool.partition(".")
        for sql, value in (("app=?", app or (slug if dot else "")), ("tool=?", name if dot else tool), ("key_id=?", key), ("status=?", status)):
            if value:
                where.append(sql)
                args.append(value)
        if q:
            where.append("(app||'.'||tool||' '||args||' '||agent||' '||COALESCE(key_name,'')||' '||COALESCE(message,'')) LIKE ? ESCAPE '\\'")
            args.append(like(q))
        rows = self.db.q(f"SELECT * FROM calls WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", (*args, limit + 1))
        return {"calls": [self.out(r) for r in rows[:limit]], "next_before": rows[limit - 1]["id"] if len(rows) > limit else None}

    # ---------------------------------------------------------------- counting

    def day_counts(self, app_id: int | None = None) -> dict[int, tuple[int, int]]:
        """app id → (calls, errors) in the last 24 hours. Refused and waiting calls never reached the app."""
        rows = self.db.q("SELECT app_id, COUNT(*) n, SUM(status='error') e FROM calls WHERE at>? AND status IN ('ok','error')"
                         + (" AND app_id=?" if app_id is not None else "") + " GROUP BY app_id",
                         (self.clock() - 86400, *(() if app_id is None else (app_id,))))
        return {r["app_id"]: (r["n"], r["e"]) for r in rows}

    def key_counts(self) -> dict[int, int]:
        return {r["key_id"]: r["n"] for r in self.db.q("SELECT key_id, COUNT(*) n FROM calls WHERE at>? AND key_id IS NOT NULL GROUP BY key_id",
                                                       (self.clock() - 86400,))}

    def tool_counts(self, days: int = 30) -> dict[tuple[int, str], dict[str, Any]]:
        """(app id, tool) → {calls, errors, last_at, avg_ms}"""
        rows = self.db.q("SELECT app_id, tool, COUNT(*) calls, SUM(status='error') errors, MAX(at) last_at, CAST(AVG(ms) AS INTEGER) avg_ms "
                         "FROM calls WHERE at>? AND status IN ('ok','error') GROUP BY app_id, tool", (self.clock() - days * 86400,))
        return {(r["app_id"], r["tool"]): r for r in rows}

    def prune(self, days: int) -> None:
        t = self.clock()
        self.db.x("UPDATE calls SET cleared=1, args='', message=NULL, note=NULL WHERE cleared=0 AND at<?", (t - days * 86400,))
        oldest = t - max(days, COUNTED_DAYS) * 86400
        self.db.x("DELETE FROM calls WHERE at<?", (oldest,))
        self.db.x("DELETE FROM starts WHERE at<?", (oldest,))
        self.db.x("DELETE FROM activity WHERE at<?", (t - max(days, 90) * 86400,))
