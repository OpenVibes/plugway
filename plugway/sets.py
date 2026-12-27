"""Task sets: apps one kind of work needs, kept awake together until the set is switched off or nobody has called any of
them for a while."""

from __future__ import annotations

import time
from typing import Any, Callable

from .activity import CHANGED, Activity
from .actor import Actor
from .apps import Apps
from .bus import Bus
from .db import DB, Conflict, Invalid, NotFound, iso, jdump, jload
from .manage import APP, BOOL, FROM, INT, STR, TO, Manage, schema
from .ops import Ops
from .power import Power
from .profiles import Profiles

FIELDS = ("name", "apps", "idle_minutes")
MOST = 50
PLUGWAY = Actor("Plugway", "plugway")


class Sets:
    def __init__(self, db: DB, bus: Bus, apps: Apps, control: Power, ops: Ops, profiles: Profiles, activity: Activity, manage: Manage,
                 clock: Callable[[], float] = time.time) -> None:
        self.db, self.bus, self.apps, self.control, self.ops = db, bus, apps, control, ops
        self.profiles, self.activity, self.manage, self.clock = profiles, activity, manage, clock
        self.rows: dict[int, dict[str, Any]] = {}
        self._load()
        control.kept = self.keeps
        control.on_tick.append(self.tick)
        profiles.set_apps = self.slugs
        activity.undoers["set"] = self._undo
        self._add_tools(manage)

    def _load(self) -> None:
        self.rows = {r["id"]: {**r, "apps": jload(r["apps"], [])} for r in self.db.q("SELECT * FROM sets")}

    # ---------------------------------------------------------------- reading

    def get(self, set_id: int) -> dict[str, Any]:
        if set_id not in self.rows:
            raise NotFound("There is no such set.")
        return self.rows[set_id]

    def named(self, name: str) -> dict[str, Any] | None:
        return next((r for r in self.rows.values() if r["name"].lower() == name.strip().lower()), None)

    def keeps(self, app_id: int) -> bool:
        """Whether a set that is on wants this app awake."""
        return any(r["on_since"] and app_id in r["apps"] for r in self.rows.values())

    def _apps(self, row: dict[str, Any]) -> list[dict[str, Any]]:
        return [a for i in row["apps"] if (a := self.apps.find(i))]

    def slugs(self, set_id: int) -> list[str] | None:
        return [a["slug"] for a in self._apps(self.rows[set_id])] if set_id in self.rows else None

    def ends_at(self, row: dict[str, Any]) -> float | None:
        if not row["on_since"]:
            return None
        last = [a["last_call_at"] or 0.0 for a in self._apps(row)]
        return max(row["on_since"], *last, 0.0) + row["idle_minutes"] * 60

    def out(self, row: dict[str, Any]) -> dict[str, Any]:
        last = max((a["last_call_at"] or 0.0 for a in self._apps(row)), default=0.0)
        return {"id": row["id"], "name": row["name"], "apps": self.slugs(row["id"]), "on": bool(row["on_since"]), "on_since": iso(row["on_since"]),
                "idle_minutes": row["idle_minutes"], "last_call_at": iso(last or None), "ends_at": iso(self.ends_at(row))}

    def list(self, lo: float | None = None, hi: float | None = None) -> list[dict[str, Any]]:
        rows = self.rows.values()
        if lo is not None or hi is not None:
            rows = [r for r in rows if (lo is None or r["created_at"] >= lo) and (hi is None or r["created_at"] < hi)]
        return [self.out(r) for r in sorted(rows, key=lambda r: r["name"].lower())]

    # ---------------------------------------------------------------- changing

    def _clean(self, new: dict[str, Any], row: dict[str, Any] | None) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if new.get("name") is not None or row is None:
            out["name"] = " ".join(str(new.get("name") or "").split())[:60]
            if not out["name"]:
                raise Invalid("Give the set a name.")
            other = self.named(out["name"])
            if other and other is not row:
                raise Conflict("There is already a set with this name.")
        if new.get("apps") is not None:
            out["apps"] = list(dict.fromkeys(self.apps.get(s)["id"] for s in new["apps"]))
        if new.get("idle_minutes") is not None:
            if not 1 <= new["idle_minutes"] <= 1440:
                raise Invalid("Quiet minutes go from 1 to 1,440.")
            out["idle_minutes"] = new["idle_minutes"]
        return out

    def _may_wake(self, app_ids: list[int], who: Actor) -> None:
        """A set must not be a way around "off" or "ask me first"."""
        for app in filter(None, map(self.apps.find, app_ids)):
            if app["mode"] == "disconnected":
                continue
            if not self.control.may_use(app):
                who.need_person(f"switch {app['name']} on", askable=True)
            if app["state"] not in ("on", "waking"):
                self.ops.may_start(app, who)

    def _may_widen(self, row: dict[str, Any], app_ids: list[int], who: Actor) -> None:
        if set(app_ids) - set(row["apps"]) and self._users(row["id"]):
            who.need_person("add apps to a set that decides what a profile sees", askable=True)

    def _users(self, set_id: int) -> list[str]:
        return [r["name"] for r in self.db.q("SELECT name FROM profiles WHERE set_id=? ORDER BY name", (set_id,))]

    def create(self, new: dict[str, Any], who: Actor) -> dict[str, Any]:
        if len(self.rows) >= MOST:
            raise Invalid(f"There are {MOST} sets already. Delete one first.")
        fields = {"apps": [], "idle_minutes": 120, **self._clean(new, None)}
        try:
            with self.db.tx():
                row = self._insert({**fields, "created_at": self.clock()})
                self._log(who, f"Made the set {row['name']}.", row["id"], None, {k: row[k] for k in FIELDS},
                          kind="plugway.set.created", title=row["name"])
        except BaseException:
            self._load()
            raise
        return row

    def _insert(self, fields: dict[str, Any]) -> dict[str, Any]:
        set_id = self.db.insert("sets", {**fields, "apps": jdump(fields["apps"])})
        self._load()
        return self.rows[set_id]

    def change(self, set_id: int, new: dict[str, Any], who: Actor) -> dict[str, Any]:
        row = self.get(set_id)
        fields = {k: v for k, v in self._clean(new, row).items() if row[k] != v}
        if not fields:
            return row
        if "apps" in fields:
            self._may_widen(row, fields["apps"], who)
            if row["on_since"]:
                self._may_wake([i for i in fields["apps"] if i not in row["apps"]], who)
        before = {k: row[k] for k in fields}
        said = {"apps": "apps", "idle_minutes": "quiet minutes"}
        try:
            with self.db.tx():
                self._store(row, fields)
                self._log(who, f"Changed the set {before.get('name', row['name'])} ({', '.join(said.get(k, k) for k in fields)}).",
                          set_id, before, fields, kind="plugway.set.updated", title=row["name"])
        except BaseException:
            self._load()
            raise
        return row

    def _store(self, row: dict[str, Any], fields: dict[str, Any]) -> None:
        """Saves columns, then wakes what the set now keeps awake and lets go of what it doesn't."""
        was = self._kept_by(row)
        self.db.update("sets", row["id"], {k: jdump(v) if k == "apps" else v for k, v in fields.items()})
        row.update(fields)
        now = self._kept_by(row)

        def finish() -> None:
            for app in filter(None, map(self.apps.find, was | now)):
                if app["id"] in now - was and self.control.can(app) and app["mode"] != "disconnected" and self.control.state(app) != "on":
                    self.control.wake_soon(app)
                elif app["id"] in was - now:
                    self.control.let_go(app)
                self.apps.publish(app)          # when it falls asleep has changed
            if "apps" in fields:
                self.apps.version += 1          # a profile may show agents this set's apps
                self.bus.publish("profiles")

        self.db.after(finish)

    @staticmethod
    def _kept_by(row: dict[str, Any]) -> set[int]:
        return set(row["apps"]) if row["on_since"] else set()

    def switch(self, set_id: int, on: bool, who: Actor) -> dict[str, Any]:
        row = self.get(set_id)
        if on == bool(row["on_since"]):
            return row
        if on:
            self._may_wake(row["apps"], who)
        try:
            with self.db.tx():
                self._store(row, {"on_since": self.clock() if on else None})
                self.activity.add(
                    who, f"Switched the set {row['name']} {'on' if on else 'off'}.",
                    kind="plugway.set.switched", obj=f"set:{set_id}", title=row["name"],
                )
                self.db.after(lambda: self.bus.publish("sets"))
        except BaseException:
            self._load()
            raise
        return row

    def delete(self, set_id: int, who: Actor) -> None:
        row = self.get(set_id)
        if users := self._users(set_id):
            raise Conflict(f"The profile {users[0]} shows this set's apps. Choose other apps for it first.")
        try:
            with self.db.tx():
                self._store(row, {"on_since": None})
                self.db.x("DELETE FROM sets WHERE id=?", (set_id,))
                del self.rows[set_id]
                self._log(who, f"Deleted the set {row['name']}.", set_id, {k: row[k] for k in FIELDS}, None,
                          kind="plugway.set.deleted", title=row["name"])
        except BaseException:
            self._load()
            raise

    def tick(self) -> None:
        """A set nobody has used for its quiet minutes switches itself off, but never during a call."""
        for row in list(self.rows.values()):
            ends = self.ends_at(row)
            if ends is not None and ends <= self.clock() and not any(self.control.calls.get(i) for i in row["apps"]):
                try:
                    with self.db.tx():
                        self._store(row, {"on_since": None})
                        self.activity.add(
                            PLUGWAY, f"The set {row['name']} switched itself off after {row['idle_minutes']} quiet minutes.",
                            kind="plugway.set.switched", obj=f"set:{row['id']}", title=row["name"],
                        )
                        self.db.after(lambda: self.bus.publish("sets"))
                except BaseException:
                    self._load()
                    raise

    # ---------------------------------------------------------------- undo

    def _log(self, who: Actor, text: str, set_id: int, before: dict[str, Any] | None, after: dict[str, Any] | None,
             *, kind: str, title: str) -> None:
        self.activity.add(who, text, undo=("set", {"id": set_id, "before": before, "after": after}),
                          kind=kind, obj=f"set:{set_id}", title=title)
        self.db.after(lambda: self.bus.publish("sets"))

    def _undo(self, plan: dict[str, Any], who: Actor) -> None:
        before, after = plan["before"], plan["after"]
        row = self.rows.get(plan["id"])
        if after is None:                   # it was deleted
            if row or self.named(before["name"]):
                raise Conflict(CHANGED)
            self._insert({"id": plan["id"], **before, "created_at": self.clock()})
        elif not row or any(row[k] != v for k, v in after.items()):
            raise Conflict(CHANGED)
        elif before is None:                # it was made
            if self._users(row["id"]):
                raise Conflict(CHANGED)
            self._store(row, {"on_since": None})
            self.db.x("DELETE FROM sets WHERE id=?", (row["id"],))
            del self.rows[row["id"]]
        else:
            other = self.named(before.get("name", row["name"]))
            if other and other is not row:
                raise Conflict(CHANGED)
            back = before.get("apps", row["apps"])
            self._may_widen(row, back, who)
            if row["on_since"]:
                self._may_wake([i for i in back if i not in row["apps"]], who)
            self._store(row, before)
        self.bus.publish("sets")

    # ---------------------------------------------------------------- for agents with a full key

    def _add_tools(self, manage: Manage) -> None:
        manage.add("list_sets", "List the task sets: apps that are switched on together for one kind of work. Optional from/to filter by when added.",
                   "read", schema(**{"from": FROM, "to": TO}), self._tool_list)
        manage.add("save_set", "Make a task set, or change the one with this name.", "write",
                   schema("name", name=STR, apps={"type": "array", "items": APP, "description": "All apps of the set, by short name"},
                          idle_minutes={**INT, "description": "Minutes without a call until it switches itself off (120)"},
                          new_name={**STR, "description": "Only to rename it"}), self._tool_save)
        manage.add("switch_set", "Switch a task set on (its apps wake and stay awake) or off.", "write", schema("name on", name=STR, on=BOOL),
                   self._tool_switch)

    def _said(self, row: dict[str, Any]) -> str:
        return f"{row['name']}: {'on' if row['on_since'] else 'off'}, apps: {', '.join(self.slugs(row['id']) or []) or 'none'}"

    def _tool_list(self, who: Actor, args: dict[str, Any]) -> str:
        lo, hi = self.manage.changes.bounds(args.get("from"), args.get("to"))
        rows = list(self.rows.values())
        if lo is not None or hi is not None:
            rows = [r for r in rows if (lo is None or r["created_at"] >= lo) and (hi is None or r["created_at"] < hi)]
        empty = "No sets match that time range." if (lo is not None or hi is not None) else "There are no sets yet."
        return "\n".join(f"- {self._said(r)}, {r['idle_minutes']} quiet minutes"
                         for r in sorted(rows, key=lambda r: r["name"].lower())) or empty

    def _tool_save(self, who: Actor, args: dict[str, Any]) -> str:
        new = {k: args[k] for k in ("apps", "idle_minutes") if k in args}
        name, row = args.get("new_name") or args["name"], self.named(args["name"])
        row = self.change(row["id"], {**new, "name": name}, who) if row else self.create({**new, "name": name}, who)
        return f"Saved. {self._said(row)}"

    def _tool_switch(self, who: Actor, args: dict[str, Any]) -> str:
        row = self.named(args["name"])
        if not row:
            raise NotFound(f"There is no set called {args['name'][:60]}. Sets: {', '.join(r['name'] for r in self.rows.values()) or 'none yet'}.")
        return self._said(self.switch(row["id"], args["on"], who))
