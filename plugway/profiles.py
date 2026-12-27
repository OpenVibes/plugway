"""Profiles: which apps a key sees, how they are given to it, and which wake by themselves.

A profile is a database row; `Profiles.view` turns it into a `View`, everything the gateway needs to know about one
profile at one moment."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

from .activity import CHANGED, Activity
from .actor import Actor
from .apps import BUILTIN, Apps, Tool
from .bus import Bus
from .db import DB, Conflict, Invalid, NotFound, jdump, jload
from .policies import ORDER, Policies

FIELDS = ("name", "mode", "apps", "set_id", "read_only", "wake", "pins")


@dataclass(frozen=True)
class View:
    row: dict[str, Any]
    apps: list[dict[str, Any]]              # connected apps this profile sees
    policies: "Policies"

    @property
    def id(self) -> int:
        return self.row["id"]

    @property
    def direct(self) -> bool:
        return self.row["mode"] == "direct"

    def sees(self, app_id: int) -> bool:
        return any(a["id"] == app_id for a in self.apps)

    def policy(self, tool: Tool) -> tuple[str, str]:
        return self.policies.of(self.row, tool)

    def wake_rule(self, app: dict[str, Any]) -> str:
        return (jload(self.row["wake"], {}) or {}).get(str(app["id"])) or app["wake_rule"]


class Profiles:
    def __init__(self, db: DB, bus: Bus, apps: Apps, policies: Policies, activity: Activity,
                 clock: Callable[[], float] = time.time) -> None:
        self.db, self.bus, self.apps, self.policies, self.activity, self.clock = db, bus, apps, policies, activity, clock
        self.set_apps: Callable[[int], list[str] | None] = lambda set_id: None     # task sets: slugs of a set, None = no such set
        self.costs: Callable[[View], dict[str, int]] = lambda view: {"instructions": 0, "tools": 0, "total": 0, "direct": 0}
        activity.undoers["profile"] = self._undo
        activity.undoers["policies"] = self._undo_policies

    # ---------------------------------------------------------------- reading

    def row(self, profile_id: int) -> dict[str, Any]:
        p = self.db.one("SELECT * FROM profiles WHERE id=?", (profile_id,))
        if not p:
            raise NotFound("There is no such profile.")
        return p

    def default(self) -> dict[str, Any]:
        return self.db.one("SELECT * FROM profiles WHERE is_default=1") or {}

    def view(self, profile_id: int | None = None) -> View:
        row = self.row(profile_id) if profile_id else self.default()
        apps = self.apps.connected()
        chosen = jload(row["apps"], "all")
        if chosen != "all":
            apps = [a for a in apps if a["id"] in chosen]
        if row["set_id"] is not None:
            in_set = self.set_apps(row["set_id"]) or []
            apps = [a for a in apps if a["slug"] in in_set]
        return View(row, apps, self.policies)

    def out(self, row: dict[str, Any]) -> dict[str, Any]:
        slug = {a["id"]: a["slug"] for a in self.apps.all()}
        chosen = jload(row["apps"], "all")
        return {"id": row["id"], "name": row["name"], "is_default": bool(row["is_default"]), "mode": row["mode"],
                "apps": "all" if chosen == "all" else [slug[i] for i in chosen if i in slug],
                "set_id": row["set_id"], "read_only": bool(row["read_only"]),
                "wake": {slug[int(i)]: r for i, r in jload(row["wake"], {}).items() if int(i) in slug},
                "pins": [f"{slug[i]}.{t}" for i, t in jload(row["pins"], []) if i in slug and self.apps.tool(i, t)],
                "keys": self.db.val("SELECT COUNT(*) FROM keys WHERE profile_id=?", (row["id"],), 0),
                "policies": self.db.val("SELECT COUNT(*) FROM policies WHERE profile_id=?", (row["id"],), 0),
                "tokens": self.costs(self.view(row["id"]))}

    def list(self) -> list[dict[str, Any]]:
        return [self.out(r) for r in self.db.q("SELECT * FROM profiles ORDER BY is_default DESC, name COLLATE NOCASE")]

    # ---------------------------------------------------------------- changing

    def _clean(self, new: dict[str, Any], row: dict[str, Any] | None) -> dict[str, Any]:
        """API fields → columns, checked."""
        out: dict[str, Any] = {}
        if "name" in new:
            out["name"] = str(new["name"] or "").strip()[:60]
            if not out["name"]:
                raise Invalid("Give the profile a name.")
            if self.db.val("SELECT 1 FROM profiles WHERE name=? COLLATE NOCASE AND id IS NOT ?", (out["name"], row and row["id"])):
                raise Conflict("There is already a profile with this name.")
        if new.get("mode") is not None:
            if new["mode"] not in ("compact", "direct"):
                raise Invalid("A profile's mode is compact or direct.")
            out["mode"] = new["mode"]
        if new.get("apps") is not None:
            out["apps"] = jdump("all" if new["apps"] == "all" else sorted({self.apps.get(s)["id"] for s in new["apps"]}))
        if "set_id" in new:
            if new["set_id"] is not None and self.set_apps(new["set_id"]) is None:
                raise Invalid("There is no such task set.")
            out["set_id"] = new["set_id"]
        if new.get("read_only") is not None:
            out["read_only"] = int(new["read_only"])
        if new.get("wake") is not None:
            if any(r not in ("auto", "ask") for r in new["wake"].values()):
                raise Invalid("A wake rule is auto or ask.")
            out["wake"] = jdump({str(self.apps.get(s)["id"]): r for s, r in new["wake"].items()})
        if new.get("pins") is not None:
            pins = []
            for ref in new["pins"]:
                slug, _, name = str(ref).partition(".")
                app = self.apps.get(slug)
                if not self.apps.tool(app["id"], name):
                    raise Invalid(f"There is no tool called {ref}.")
                pins.append([app["id"], name])
            out["pins"] = jdump([p for i, p in enumerate(pins) if p not in pins[:i]])
        return out

    def _loosens(self, old: dict[str, Any], new: dict[str, Any]) -> bool:
        """Whether keys with this profile could do more, or do it with fewer questions, than before."""
        was, now = jload(old["apps"], "all"), jload(new["apps"], "all")
        more_apps = was != "all" and (now == "all" or bool(set(now) - set(was)))
        other_set = old["set_id"] is not None and new["set_id"] != old["set_id"]
        old_wake, new_wake = jload(old["wake"], {}), jload(new["wake"], {})
        rule = lambda wake, i: wake.get(i) or (self.apps.rows.get(int(i)) or {}).get("wake_rule")      # noqa: E731
        less_asking = any(rule(old_wake, i) == "ask" and rule(new_wake, i) != "ask" for i in {*old_wake, *new_wake})
        return more_apps or other_set or bool(old["read_only"] and not new["read_only"]) or less_asking

    def create(self, new: dict[str, Any], who: Actor) -> dict[str, Any]:
        fields = self._clean({"name": "", **new}, None)
        with self.db.tx():
            pid = self.db.insert("profiles", {**fields, "created_at": self.clock()})
            self.activity.add(
                who, f"Made the profile {fields['name']}.", undo=("profile", {"id": pid, "before": None, "after": self._part(pid, FIELDS)}),
                kind="plugway.profile.created", obj=f"profile:{pid}", title=fields["name"],
            )
            self.db.after(lambda: self.bus.publish("profiles"))
        return self.row(pid)

    def _part(self, pid: int, fields: tuple[str, ...]) -> dict[str, Any]:
        row = self.row(pid)
        return {k: row[k] for k in fields}

    def change(self, pid: int, new: dict[str, Any], who: Actor, text: str = "") -> dict[str, Any]:
        old = self.row(pid)
        fields = {k: v for k, v in self._clean(new, old).items() if old[k] != v}
        if not fields:
            return old
        if self._loosens(old, {**old, **fields}):
            who.need_person("let a profile do more than before", askable=True)
        with self.db.tx():
            self.db.update("profiles", pid, fields)
            what = ", ".join({"set_id": "task set", "read_only": "read only", "wake": "wake rules"}.get(k, k) for k in fields)
            self.activity.add(
                who, text or f"Changed the profile {old['name']} ({what}).",
                undo=("profile", {"id": pid, "before": {k: old[k] for k in fields}, "after": fields}),
                kind="plugway.profile.updated", obj=f"profile:{pid}", title=fields.get("name", old["name"]),
            )
            self.db.after(lambda: self.bus.publish("profiles"))
        return self.row(pid)

    def delete(self, pid: int, who: Actor) -> None:
        row = self.row(pid)
        if row["is_default"]:
            raise Conflict("The default profile can't be deleted.")
        if self.db.val("SELECT COUNT(*) FROM keys WHERE profile_id=?", (pid,), 0):
            raise Conflict("Keys still use this profile. Give them another one first.")
        rules = self.db.q("SELECT app_id, tool, policy FROM policies WHERE profile_id=?", (pid,))
        with self.db.tx():
            self.db.x("DELETE FROM profiles WHERE id=?", (pid,))
            self.activity.add(
                who, f"Deleted the profile {row['name']}.",
                undo=("profile", {"id": pid, "before": {k: row[k] for k in FIELDS} | {"rules": rules}, "after": None}),
                kind="plugway.profile.deleted", obj=f"profile:{pid}", title=row["name"],
            )
            self.db.after(self.policies.reload)
            self.db.after(lambda: self.bus.publish("profiles"))

    def _undo(self, plan: dict[str, Any], who: Actor) -> None:
        pid, before, after = plan["id"], plan["before"], plan["after"]
        now = self.db.one("SELECT * FROM profiles WHERE id=?", (pid,))
        if before is None:                      # it was made: delete it
            if not now or any(now[k] != v for k, v in after.items()) or self.db.val("SELECT 1 FROM keys WHERE profile_id=?", (pid,)):
                raise Conflict(CHANGED)
            self.db.x("DELETE FROM profiles WHERE id=?", (pid,))
        elif after is None:                     # it was deleted: bring it back
            if now or self.db.val("SELECT 1 FROM profiles WHERE name=? COLLATE NOCASE", (before["name"],)):
                raise Conflict(CHANGED)
            rules = before.pop("rules")
            self.db.insert("profiles", {"id": pid, **before, "created_at": self.clock()})
            for r in rules:
                self.db.x("INSERT INTO policies(profile_id, app_id, tool, policy) VALUES(?,?,?,?)", (pid, r["app_id"], r["tool"], r["policy"]))
            self.policies.reload()
        else:
            if not now or any(now[k] != v for k, v in after.items()):
                raise Conflict(CHANGED)
            if self._loosens(now, {**now, **before}):
                who.need_person("undo this, because it lets a profile do more", askable=True)
            self.db.update("profiles", pid, before)
        self.bus.publish("profiles")

    # ---------------------------------------------------------------- policies

    def tool_of(self, ref: str) -> Tool:
        slug, _, name = ref.partition(".")
        tool = self.policies.builtin.get(name) if slug == BUILTIN else self.apps.tool(self.apps.get(slug)["id"], name)
        if not tool:
            raise NotFound(f"There is no tool called {ref}.")
        return tool

    def set_policies(self, pid: int, wanted: list[tuple[str, str | None]], who: Actor, text: str = "") -> int:
        """Sets rules for tools (None = back to the default). Returns how many changed."""
        row = self.row(pid)
        if any(policy not in (None, *ORDER) for _, policy in wanted):
            raise Invalid("A tool's rule is allow, ask or block.")
        todo = [(self.tool_of(ref), policy) for ref, policy in wanted]
        before = [(t, self.policies.rule(pid, t)) for t, _ in todo]
        todo = [(t, p) for (t, p), (_, was) in zip(todo, before) if p != was]
        before = [(t, was) for t, was in before if any(t == x for x, _ in todo)]
        if not todo:
            return 0
        if any(self.policies.loosens(row, t, p) for t, p in todo):
            who.need_person("loosen a rule", askable=True)
        if not text:
            t, p = todo[0]
            text = f"{t.ref} in {row['name']}: {p or 'back to its default'}." if len(todo) == 1 else f"Changed {len(todo)} tool rules in {row['name']}."
        pack = lambda rules: [[t.app_id, t.name, p] for t, p in rules]      # noqa: E731
        try:
            with self.db.tx():
                self._write(pid, todo)
                self.activity.add(
                    who, text, todo[0][0].app if len({t.app for t, _ in todo}) == 1 else None,
                    undo=("policies", {"id": pid, "before": pack(before), "after": pack(todo)}),
                    kind="plugway.policy.updated", obj=f"profile:{pid}", title=row["name"],
                )
        except BaseException:
            self.policies.reload()
            raise
        return len(todo)

    def _write(self, pid: int, rules: list[tuple[Tool, str | None]]) -> None:
        with self.db.tx():
            for t, p in rules:
                self.policies.set(pid, t, p)
            self.db.after(lambda: self.bus.publish("profiles"))

    def _undo_policies(self, plan: dict[str, Any], who: Actor) -> None:
        row = self.db.one("SELECT * FROM profiles WHERE id=?", (plan["id"],))
        find = lambda i, name: self.policies.builtin.get(name) if i == 0 else self.apps.tool(i, name)      # noqa: E731
        after = [(find(i, n), p) for i, n, p in plan["after"]]
        if not row or any(t is None or self.policies.rule(row["id"], t) != p for t, p in after):
            raise Conflict(CHANGED)
        before = [(find(i, n), p) for i, n, p in plan["before"]]
        rules = [(t, p) for t, p in before if t]
        if any(self.policies.loosens(row, t, p) for t, p in rules):
            who.need_person("undo this, because it loosens a rule", askable=True)
        self._write(row["id"], rules)
