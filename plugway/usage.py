"""What the call log adds up to: calls per day, the most used, the failing and the never used, and tokens saved."""

from __future__ import annotations

import asyncio
from datetime import datetime, time as clock_time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .apps import BUILTIN, Apps
from .calls import Calls
from .db import DB

TOP = 50


def day_starts(now: float, days: int, tz: str) -> list[tuple[str, float]]:
    """(date, its first moment) for the last `days` days in that time zone, oldest first."""
    zone = ZoneInfo(tz)
    today = datetime.fromtimestamp(now, zone).date()
    return [(d.isoformat(), datetime.combine(d, clock_time(), zone).timestamp()) for d in (today - timedelta(days=n) for n in range(days - 1, -1, -1))]


async def usage(calls: Calls, apps: Apps, days: int, tz: str) -> dict[str, Any]:
    """Counted in a thread of its own: over a month of a busy log this takes seconds, and no call may wait for it."""
    out = await asyncio.to_thread(_count, calls.db, day_starts(calls.clock(), days, tz))
    used = {t["ref"] for t in out["tools"]}
    never = [{"ref": t.ref, "tokens": t.tokens} for a in apps.connected() for t in apps.tools(a["id"]) if t.ref not in used]
    return {**out, "tools": out["tools"][:TOP], "never": never}


def _count(db: DB, starts: list[tuple[str, float]]) -> dict[str, Any]:
    since = starts[0][1]
    ends = [s for _, s in starts[1:]] + [float(1 << 40)]
    ran = "at>=? AND status IN ('ok','error')"
    per_day = []
    for (date, start), end in zip(starts, ends):
        r = db.one(f"SELECT COUNT(*) n, COALESCE(SUM(status='error'), 0) e FROM calls WHERE {ran} AND at<?", (start, end)) or {}
        per_day.append({"date": date, "calls": r["n"], "errors": r["e"]})
    stats = "COUNT(*) calls, SUM(status='error') errors, CAST(AVG(ms) AS INTEGER) avg_ms"
    tools = db.q(f"SELECT app||'.'||tool ref, {stats} FROM calls WHERE {ran} GROUP BY app, tool ORDER BY calls DESC, ref", (since,))
    failing = [{"ref": t["ref"], "errors": t["errors"],
                "last_error": db.val("SELECT message FROM calls WHERE app||'.'||tool=? AND status='error' AND at>=? ORDER BY id DESC LIMIT 1",
                                     (t["ref"], since), "")}
               for t in sorted((t for t in tools if t["errors"]), key=lambda t: -t["errors"])[:20]]
    begun = db.one("SELECT COUNT(*) n, COALESCE(SUM(MAX(direct-through, 0)), 0) saved FROM starts WHERE at>=?", (since,)) or {}
    return {
        "days": per_day, "tools": tools, "failing": failing,
        "apps": db.q(f"SELECT app slug, {stats} FROM calls WHERE {ran} AND app!=? GROUP BY app ORDER BY calls DESC", (since, BUILTIN)),
        "agents": db.q(f"SELECT COALESCE(NULLIF(agent, ''), key_name, 'unknown') name, COUNT(*) calls FROM calls WHERE {ran} GROUP BY 1 "
                       "ORDER BY calls DESC LIMIT 20", (since,)),
        "saved_tokens": begun["saved"], "sessions": begun["n"]}
