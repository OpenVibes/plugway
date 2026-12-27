"""`changes`: what changed in Plugway, built on the `activity` table (see docs/CHANGES.md).

Calls of agents stay in `recent_calls` and are never changes. Keys, tokens, headers, addresses with passwords, and
call arguments or answers never appear here. Deleted items stay known for 30 days, then expire.
"""

from __future__ import annotations

import re
import time
from typing import Any, Callable, Iterable

from . import timewords
from .actor import Actor
from .db import DB, Invalid, jload
from .secret import MASK, Redactor

APP = "plugway"
KEPT_DAYS = 30
CHUNK = 300
_HEADER_SECRET = re.compile(
    r"(?i)\b(authorization|proxy-authorization|x-api-key|api-key|x-auth-token|cookie|set-cookie)\s*:\s*(?:bearer\s+)?[^\s,;\"']+"
)


def scrub(redactor: Redactor, text: str) -> str:
    """Hide known secrets, token shapes, passwords in URLs and secret header values."""
    cleaned = redactor.scrub(text)
    return _HEADER_SECRET.sub(lambda m: f"{m.group(1)}: {MASK}", cleaned)


def actor_type_of(who: Actor) -> str:
    if who.person:
        return "me"
    if who.key is not None or who.via in ("mcp", "cli"):
        return "agent"
    if who.via == "plugway" or who.name == "Plugway":
        return "app"
    return ""


def actor_out(row: dict[str, Any], redactor: Redactor) -> dict[str, str]:
    via_raw = (row.get("via") or "").strip().lower()
    via_map = {"web": "web", "phone": "phone", "mcp": "mcp", "cli": "api", "plugway": "system", "mail": "api"}
    via = via_map.get(via_raw, "")
    atype = (row.get("actor_type") or "").strip()
    name = scrub(redactor, str(row.get("who") or ""))
    if not atype:
        if via_raw in ("web", "phone"):
            atype = "me"
        elif via_raw in ("mcp", "cli"):
            atype = "agent"
        elif via_raw == "plugway" and name == "Plugway":
            atype = "app"
    return {"type": atype, "name": name, "via": via}


def wanted(kinds: str | Iterable[str] | None) -> list[str]:
    """Whole-part prefixes: `app`, `app.deleted`, `plugway.app`, as a comma string or list."""
    if not kinds:
        return []
    raw = [kinds] if isinstance(kinds, str) else list(kinds)
    clean = [k.strip().lower() for part in raw for k in str(part).split(",") if k.strip()]
    return [APP if k == APP else f"{APP}.{k.removeprefix(APP + '.')}" for k in clean]


def parse_obj(obj: str) -> tuple[str, int | None]:
    kind, sep, raw = (obj or "").partition(":")
    return (kind, int(raw)) if sep and raw.isdigit() else ("", None)


def undo_meta(item: dict[str, Any], plan: dict[str, Any], db: DB) -> tuple[str, str, str]:
    """Compute (kind, object, title) for the new activity row recording an undo."""
    how = plan.get("how")
    old_title = str(item.get("title") or "")
    if how == "app":
        aid = plan.get("id")
        did = plan.get("did")
        row = db.one("SELECT name FROM apps WHERE id=?", (aid,)) if aid is not None else None
        live_name = row["name"] if row else ""
        obj = f"app:{aid}" if aid is not None else ""
        if did == "add":
            return f"{APP}.app.deleted", obj, old_title or live_name or str(item.get("app") or "")
        if did == "remove":
            return f"{APP}.app.restored", obj, live_name or old_title or str(item.get("app") or "")
        before = plan.get("before") if isinstance(plan.get("before"), dict) else {}
        return f"{APP}.app.updated", obj, str(before.get("name") or live_name or old_title or item.get("app") or "")
    if how == "set":
        sid = plan.get("id")
        before, after = plan.get("before"), plan.get("after")
        row = db.one("SELECT name FROM sets WHERE id=?", (sid,)) if sid is not None else None
        live_name = row["name"] if row else ""
        obj = f"set:{sid}" if sid is not None else ""
        if before is None:
            name = after.get("name") if isinstance(after, dict) else ""
            return f"{APP}.set.deleted", obj, str(name or old_title)
        if after is None:
            name = before.get("name") if isinstance(before, dict) else ""
            return f"{APP}.set.restored", obj, str(name or live_name or old_title)
        name = before.get("name") if isinstance(before, dict) else ""
        return f"{APP}.set.updated", obj, str(name or live_name or old_title)
    if how == "profile":
        pid = plan.get("id")
        before, after = plan.get("before"), plan.get("after")
        row = db.one("SELECT name FROM profiles WHERE id=?", (pid,)) if pid is not None else None
        live_name = row["name"] if row else ""
        obj = f"profile:{pid}" if pid is not None else ""
        if before is None:
            name = after.get("name") if isinstance(after, dict) else ""
            return f"{APP}.profile.deleted", obj, str(name or old_title)
        if after is None:
            name = before.get("name") if isinstance(before, dict) else ""
            return f"{APP}.profile.restored", obj, str(name or live_name or old_title)
        name = before.get("name") if isinstance(before, dict) else ""
        return f"{APP}.profile.updated", obj, str(name or live_name or old_title)
    if how == "policies":
        pid = plan.get("id")
        row = db.one("SELECT name FROM profiles WHERE id=?", (pid,)) if pid is not None else None
        obj = f"profile:{pid}" if pid is not None else ""
        return f"{APP}.policy.updated", obj, str((row["name"] if row else "") or old_title)
    if how == "instructions":
        return f"{APP}.instructions.updated", "", "Instructions"
    return f"{APP}.activity.recorded", "", ""


def derive_old(
    row: dict[str, Any],
    apps_by_id: dict[int, dict[str, Any]],
    apps_by_slug: dict[str, dict[str, Any]],
    profiles_by_id: dict[int, dict[str, Any]],
    sets_by_id: dict[int, dict[str, Any]],
) -> tuple[str, str, str]:
    """Derive (kind, object, title) for a pre-0.1.2 activity row solely from stored structured columns."""
    plan = jload(row.get("undo"))
    if isinstance(plan, dict):
        how = plan.get("how")
        if how == "app" and isinstance(plan.get("id"), int):
            aid = plan["id"]
            did = plan.get("did")
            kind = {"add": f"{APP}.app.created", "change": f"{APP}.app.updated", "remove": f"{APP}.app.deleted"}.get(
                did, f"{APP}.app.updated"
            )
            after = plan.get("after") if isinstance(plan.get("after"), dict) else {}
            live = apps_by_id.get(aid)
            title = str((after.get("name") if did == "change" else "") or (live["name"] if live else "") or row.get("app") or "")
            return kind, f"app:{aid}", title
        if how == "set" and isinstance(plan.get("id"), int):
            sid = plan["id"]
            before, after = plan.get("before"), plan.get("after")
            live = sets_by_id.get(sid)
            if before is None:
                name = after.get("name") if isinstance(after, dict) else ""
                return f"{APP}.set.created", f"set:{sid}", str(name or (live["name"] if live else ""))
            if after is None:
                name = before.get("name") if isinstance(before, dict) else ""
                return f"{APP}.set.deleted", f"set:{sid}", str(name or "")
            a_name = after.get("name") if isinstance(after, dict) else ""
            b_name = before.get("name") if isinstance(before, dict) else ""
            return f"{APP}.set.updated", f"set:{sid}", str(a_name or (live["name"] if live else "") or b_name)
        if how == "profile" and isinstance(plan.get("id"), int):
            pid = plan["id"]
            before, after = plan.get("before"), plan.get("after")
            live = profiles_by_id.get(pid)
            if before is None:
                name = after.get("name") if isinstance(after, dict) else ""
                return f"{APP}.profile.created", f"profile:{pid}", str(name or (live["name"] if live else ""))
            if after is None:
                name = before.get("name") if isinstance(before, dict) else ""
                return f"{APP}.profile.deleted", f"profile:{pid}", str(name or "")
            a_name = after.get("name") if isinstance(after, dict) else ""
            b_name = before.get("name") if isinstance(before, dict) else ""
            return f"{APP}.profile.updated", f"profile:{pid}", str(a_name or (live["name"] if live else "") or b_name)
        if how == "policies" and isinstance(plan.get("id"), int):
            pid = plan["id"]
            live = profiles_by_id.get(pid)
            return f"{APP}.policy.updated", f"profile:{pid}", str(live["name"] if live else "")
        if how == "instructions":
            return f"{APP}.instructions.updated", "", "Instructions"

    slug = row.get("app")
    if slug:
        live = apps_by_slug.get(slug)
        return f"{APP}.app.updated", f"app:{live['id']}" if live else "", str(live["name"] if live else slug)
    return f"{APP}.activity.recorded", "", ""


def _marks(n: int) -> str:
    return ",".join("?" * n)


class Changes:
    def __init__(self, db: DB, redactor: Redactor, tz: str = "UTC", clock: Callable[[], float] = time.time) -> None:
        self.db, self.redactor, self.tz_name, self.clock = db, redactor, tz, clock
        self.tz = timewords.zone(tz)

    def bounds(self, from_s: str | None, to_s: str | None) -> tuple[float | None, float | None]:
        try:
            return timewords.span(from_s, to_s, self.tz, self.clock())
        except timewords.BadTime as e:
            raise Invalid(str(e)) from None

    def list(
        self,
        *,
        from_s: str | None = None,
        to_s: str | None = None,
        kinds: str | Iterable[str] | None = None,
        actor: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        now = self.clock()
        lo, hi = self.bounds(from_s, to_s)
        where: list[str] = ["1=1"]
        args: list[Any] = []
        if lo is not None:
            where.append("at>=?")
            args.append(lo)
        if hi is not None:
            where.append("at<?")
            args.append(hi)

        cur_at: float | None = None
        cur_id: int | None = None
        if cursor is not None and str(cursor).strip() != "":
            s = str(cursor).strip()
            if not s.isdigit() or int(s) < 1:
                raise Invalid("That cursor isn't one of ours. Start from the first page.")
            cid = int(s)
            row = self.db.one("SELECT at, id FROM activity WHERE id=?", (cid,))
            if row:
                cur_at, cur_id = float(row["at"]), int(row["id"])
            else:
                cur_id = cid

        lim = max(1, min(200, int(limit)))
        names = wanted(kinds)
        who_filter = (actor or "").strip().lower()
        cutoff = now - KEPT_DAYS * 86400

        found: list[dict[str, Any]] = []
        while len(found) <= lim:
            page_where = list(where)
            page_args = list(args)
            if cur_at is not None and cur_id is not None:
                page_where.append("(at<? OR (at=? AND id<?))")
                page_args.extend([cur_at, cur_at, cur_id])
            elif cur_id is not None:
                page_where.append("id<?")
                page_args.append(cur_id)
            rows = self.db.q(
                f"SELECT * FROM activity WHERE {' AND '.join(page_where)} ORDER BY at DESC, id DESC LIMIT ?",
                (*page_args, CHUNK),
            )
            if not rows:
                break
            for item in self._format_batch(rows, cutoff):
                if names and not any(item["kind"] == k or item["kind"].startswith(k + ".") for k in names):
                    continue
                if who_filter and who_filter not in (item["actor"]["type"].lower(), item["actor"]["name"].lower()):
                    continue
                found.append(item)
                if len(found) > lim:
                    break
            if len(rows) < CHUNK:
                break
            cur_at, cur_id = float(rows[-1]["at"]), int(rows[-1]["id"])

        page = found[:lim]
        return {"changes": page, "next_cursor": str(page[-1]["id"]) if len(found) > lim else None}

    def _format_batch(self, rows: list[dict[str, Any]], cutoff: float) -> list[dict[str, Any]]:
        app_ids: set[int] = set()
        app_slugs: set[str] = set()
        profile_ids: set[int] = set()
        set_ids: set[int] = set()
        key_ids: set[int] = set()

        for r in rows:
            if r.get("kind") is not None:
                otype, oid = parse_obj(r.get("object") or "")
                if oid is not None:
                    if otype == "app":
                        app_ids.add(oid)
                    elif otype == "profile":
                        profile_ids.add(oid)
                    elif otype == "set":
                        set_ids.add(oid)
                    elif otype == "key":
                        key_ids.add(oid)
            else:
                plan = jload(r.get("undo"))
                if isinstance(plan, dict) and isinstance(plan.get("id"), int):
                    how = plan.get("how")
                    if how == "app":
                        app_ids.add(plan["id"])
                    elif how in ("profile", "policies"):
                        profile_ids.add(plan["id"])
                    elif how == "set":
                        set_ids.add(plan["id"])
                elif r.get("app"):
                    app_slugs.add(r["app"])

        apps_by_id: dict[int, dict[str, Any]] = {}
        apps_by_slug: dict[str, dict[str, Any]] = {}
        if app_ids or app_slugs:
            clauses, qargs = [], []
            if app_ids:
                clauses.append(f"id IN ({_marks(len(app_ids))})")
                qargs.extend(app_ids)
            if app_slugs:
                clauses.append(f"slug IN ({_marks(len(app_slugs))})")
                qargs.extend(app_slugs)
            for a in self.db.q(f"SELECT id, slug, name, removed_at FROM apps WHERE {' OR '.join(clauses)}", qargs):
                apps_by_id[a["id"]] = a
                if a["removed_at"] is None or a["slug"] not in apps_by_slug:
                    apps_by_slug[a["slug"]] = a

        profiles_by_id = {
            p["id"]: p
            for p in (
                self.db.q(f"SELECT id, name FROM profiles WHERE id IN ({_marks(len(profile_ids))})", list(profile_ids))
                if profile_ids
                else []
            )
        }
        sets_by_id = {
            s["id"]: s
            for s in (
                self.db.q(f"SELECT id, name FROM sets WHERE id IN ({_marks(len(set_ids))})", list(set_ids))
                if set_ids
                else []
            )
        }
        live_keys = {
            k["id"]
            for k in (
                self.db.q(f"SELECT id FROM keys WHERE id IN ({_marks(len(key_ids))})", list(key_ids))
                if key_ids
                else []
            )
        }

        out: list[dict[str, Any]] = []
        for r in rows:
            if r.get("kind") is not None:
                kind = str(r["kind"])
                obj = str(r.get("object") or "")
                title = str(r.get("title") or "")
            else:
                kind, obj, title = derive_old(r, apps_by_id, apps_by_slug, profiles_by_id, sets_by_id)
            if self._expired(r, kind, obj, apps_by_id, profiles_by_id, sets_by_id, live_keys, cutoff):
                continue
            out.append({
                "id": int(r["id"]),
                "at": timewords.iso(float(r["at"]), self.tz),
                "kind": kind,
                "object": obj,
                "title": scrub(self.redactor, title)[:128],
                "actor": actor_out(r, self.redactor),
                "summary": scrub(self.redactor, str(r.get("text") or ""))[:200],
                "can_undo": bool(r["undo"]) and not r["undone"],
                "undone": bool(r["undone"]),
            })
        return out

    @staticmethod
    def _expired(
        r: dict[str, Any],
        kind: str,
        obj: str,
        apps_by_id: dict[int, dict[str, Any]],
        profiles_by_id: dict[int, dict[str, Any]],
        sets_by_id: dict[int, dict[str, Any]],
        live_keys: set[int],
        cutoff: float,
    ) -> bool:
        otype, oid = parse_obj(obj)
        at = float(r["at"])
        if oid is not None:
            if otype == "app":
                a = apps_by_id.get(oid)
                if a is None:
                    return at < cutoff
                if a["removed_at"] is None:
                    return False
                return float(a["removed_at"]) < cutoff
            if otype == "profile":
                return False if oid in profiles_by_id else at < cutoff
            if otype == "set":
                return False if oid in sets_by_id else at < cutoff
            if otype == "key":
                return False if oid in live_keys else at < cutoff
        if kind.endswith((".deleted", ".purged")) and at < cutoff:
            return True
        return False
