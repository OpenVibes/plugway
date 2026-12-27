"""Everything that can be done to an app, for the web, the phone and full keys alike: plug in, change, switch, unplug.

Each change is checked completely before anything is saved, ends up in the activity list, and can be undone."""

from __future__ import annotations

import re
import time
from typing import Any, Callable, Iterable

from . import twins
from .activity import CHANGED, Activity
from .actor import Actor
from .addresses import checked, server_names
from .apps import TRASH_DAYS, Apps, first_words, slugify, told
from .approvals import Approvals
from .catalog import color_for, known
from .control import PowerControl
from .db import BadGateway, Conflict, Invalid, NotFound, iso, jdump
from .profiles import Profiles
from .secret import MASK, Vault, secret_in_url
from .tokens import tokens, tool_tokens
from .upstream import Upstream
from .wire import AppError

MODES = ("always", "on_demand", "off", "disconnected")
TEXTS = {"about": 300, "note": 1000, "outside_note": 300, "unit": 100}
ADDRESS = ("transport", "url", "auth", "header_name", "secret", "command", "args", "env")
SAID = {"about_by": None, "mode_before": None, "held": None, "secret": "key", "env": "environment", "url": "address", "args": "command",
        "header_name": "header", "wake_rule": "wake rule", "idle_minutes": "quiet minutes", "unit": "power unit",
        "outside_use": "outside use", "outside_note": "outside use"}
MODE_SAID = {"always": "always on", "on_demand": "on demand", "off": "off", "disconnected": "hidden from agents"}


class Ops:
    def __init__(self, apps: Apps, upstream: Upstream, control: PowerControl, activity: Activity, approvals: Approvals, profiles: Profiles,
                 vault: Vault, names: Iterable[str] = (), clock: Callable[[], float] = time.time) -> None:
        self.apps, self.upstream, self.control, self.activity = apps, upstream, control, activity
        self.approvals, self.profiles, self.vault, self.clock = approvals, profiles, vault, clock
        self.names = tuple(names)           # how this server is reached
        activity.undoers["app"] = self._undo

    # ---------------------------------------------------------------- checking what came in

    def _columns(self, new: dict[str, Any], old: dict[str, Any], who: Actor) -> dict[str, Any]:
        """API fields → the columns that change, checked against how the app is now (or would be, when it is new)."""
        new = {k: v for k, v in new.items() if v is not None}
        out: dict[str, Any] = {k: str(new[k]).strip()[:most] for k, most in TEXTS.items() if k in new}
        if "about" in out:
            out["about_by"] = "person" if out["about"] else "app"
        if "name" in new:
            out["name"] = " ".join(str(new["name"]).split())[:60]
            if not out["name"]:
                raise Invalid("Give the app a name.")
        if "color" in new:
            if not re.fullmatch(r"#[0-9A-Fa-f]{6}", new["color"]):
                raise Invalid("A colour looks like #9ADCF0.")
            out["color"] = new["color"].upper()
        if "wake_rule" in new:
            if new["wake_rule"] not in ("auto", "ask"):
                raise Invalid("The wake rule is auto or ask.")
            out["wake_rule"] = new["wake_rule"]
        if "idle_minutes" in new:
            if not 1 <= new["idle_minutes"] <= 1440:
                raise Invalid("Quiet minutes go from 1 to 1,440.")
            out["idle_minutes"] = new["idle_minutes"]
        if "outside_use" in new:
            out["outside_use"] = int(new["outside_use"])
        out |= self._address(new, old)
        after = {**old, **out}
        if after["transport"] == "stdio" and any(out.get(k, old[k]) != old[k] for k in ADDRESS):
            who.need_person("add or change an app that runs a command")
        out = {k: v for k, v in out.items() if old[k] != v}
        if old.get("id") and old["secret"] and "url" in out and "secret" not in out:
            who.need_person("send a stored key to another address")
        if out.get("wake_rule") == "auto" and old.get("id"):
            who.need_person("let an app wake without asking", askable=True)
        twins.by_fields(out, self.apps, old["id"], server_names(*self.names), who)
        return out

    def _address(self, new: dict[str, Any], old: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if "transport" in new:
            if new["transport"] not in ("http", "stdio"):
                raise Invalid("An app is reached by http or by a command (stdio).")
            out["transport"] = new["transport"]
        if "url" in new:
            url = checked(new["url"])
            if part := secret_in_url(url):
                raise Invalid(f"The address holds a secret ({part}). Put it in the key field instead.")
            out["url"] = url
        if new.get("key") is not None:
            key = new["key"].strip()
            if MASK in key or not key.isascii() or not key.isprintable():
                raise Invalid("That isn't a whole key. Paste it again.")
            if not key:
                out["secret"] = None
            elif self.vault.open(old["secret"]) != key:
                out["secret"] = self.vault.lock(key)
        if "header_name" in new:
            out["header_name"] = new["header_name"].strip()
            if out["header_name"] and not re.fullmatch(r"[A-Za-z0-9-]{1,60}", out["header_name"]):
                raise Invalid("A header's name has only letters, digits and dashes.")
        if "auth" in new:
            if new["auth"] not in ("bearer", "header", "none"):
                raise Invalid("The key is sent as bearer, header or none.")
            out["auth"] = new["auth"]
        elif out.get("secret") and old["auth"] == "none":
            out["auth"] = "header" if out.get("header_name") else "bearer"
        if "command" in new:
            out["command"] = new["command"].strip()
        if "args" in new:
            if any(MASK in a for a in new["args"]):
                raise Invalid(f"An argument is hidden ({MASK}). Type its real value again.")
            out["args"] = jdump(new["args"])
        if new.get("env"):
            out["env"] = self._env(new["env"], old)
        after = {**old, **out}
        if after["transport"] == "http" and not after["url"]:
            raise Invalid("Give the app's address, for example http://127.0.0.1:8950/mcp.")
        if after["transport"] == "stdio" and not after["command"]:
            raise Invalid("Give the command that starts the app, for example npx.")
        if after["transport"] == "http" and after["auth"] == "header" and not after["header_name"]:
            raise Invalid("Give the name of the header that carries the key.")
        return out

    def _env(self, new: dict[str, str], old: dict[str, Any]) -> str | None:
        """Environment variables are merged; an empty value takes one away."""
        was = self.vault.open_json(old["env"])
        env = dict(was)
        for k, v in new.items():
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k):
                raise Invalid(f"{k[:40]} can't be the name of an environment variable.")
            if MASK in v:
                raise Invalid(f"The value of {k} is hidden. Type its real value again.")
            if v:
                env[k] = v
            else:
                env.pop(k, None)
        return old["env"] if env == was else self.vault.lock_json(env)

    def _mode(self, app: dict[str, Any], mode: str, confirm: bool, who: Actor) -> dict[str, Any]:
        """The columns a new mode changes, or the reason it can't be."""
        if mode not in MODES:
            raise Invalid("The mode is always, on_demand, off or disconnected.")
        if mode in ("off", "on_demand"):
            if not self.control.can(app):
                raise Conflict(f"Plugway can't start or stop {app['name']}. Link it to a power unit first, or hide it from agents instead.")
            self._outside(app, confirm)
        if mode == "always" and app.get("id") and app["state"] not in ("on", "down"):
            self.may_start(app, who)
        if mode == app["mode"]:
            return {"held": 0}
        return {"mode": mode, "held": 0, "mode_before": app["mode"] if mode == "disconnected" else None}

    @staticmethod
    def _outside(app: dict[str, Any], confirm: bool) -> None:
        if app["outside_use"] and not confirm:
            used = f" ({app['outside_note'].rstrip('.')})" if app["outside_note"] else ""
            raise Conflict(f"{app['name']} is also used by other things than agents{used}. They stop working while it's off. Confirm to go on.")

    def may_start(self, app: dict[str, Any], who: Actor) -> None:
        """Switching an app on must not be a way around "ask me first"."""
        rule = self.profiles.view(who.key["profile_id"]).wake_rule(app) if who.key else app["wake_rule"]
        if rule == "ask" and self.control.can(app):
            who.need_person(f"wake {app['name']}", askable=True)

    # ---------------------------------------------------------------- plugging in

    def _new(self, new: dict[str, Any], who: Actor) -> dict[str, Any]:
        blank = {"id": 0, "transport": "http", "url": "", "auth": "none", "header_name": "", "secret": None, "command": "", "args": "[]",
                 "env": None, "name": "", "about": "", "about_by": "app", "note": "", "unit": "", "outside_use": 0, "outside_note": "",
                 "wake_rule": "auto", "idle_minutes": 15, "mode": "always", "color": ""}
        return {**blank, **self._columns({"transport": "http", **new}, blank, who)}

    async def _read(self, app: dict[str, Any]) -> dict[str, Any]:
        try:
            reading = await self.upstream.read(app)
        except AppError as e:
            text = told({"name": app["name"] or "The app"}, e.detail)
            for secret in (self.vault.open(app["secret"]), *self.vault.open_json(app["env"]).values()):
                text = text.replace(secret, MASK) if secret else text
            raise BadGateway(text) from None
        if reading["server"].lower() == "plugway":
            raise Invalid("That's Plugway itself. Plug in one of your apps.")
        return reading

    async def test(self, new: dict[str, Any], who: Actor) -> dict[str, Any]:
        reading = await self._read(self._new({**new, "name": str(new.get("name") or "").strip() or "The app"}, who))
        from_tools = sum(tool_tokens(t["name"], str(t.get("description") or ""), t.get("inputSchema") or {}) for t in reading["tools"])
        return {"ok": True, "server": reading["server"], "tools": len(reading["tools"]), "tokens_direct": from_tools + tokens(reading["guide"]),
                "about": first_words(reading["guide"])}

    async def add(self, new: dict[str, Any], who: Actor) -> dict[str, Any]:
        if not str(new.get("name") or "").strip():
            raise Invalid("Give the app a name.")
        fields = self._new(new, who)
        mode = new.get("mode") or ("on_demand" if self.control.can(fields) else "always")
        fields |= self._mode(fields, mode, bool(new.get("confirm")), who)
        try:
            reading = await self._read(fields)
        except BadGateway:
            if not new.get("force"):
                raise
            reading = None
        if reading:
            twins.by_answer(reading, self.apps, 0, who)
        slug = self.apps.free_slug(slugify(str(new.get("slug") or fields["name"])))
        known_app = known(slug) or {}
        fields["color"] = fields["color"] or color_for(slug)
        if not fields["about"] and not reading:
            fields["about"] = known_app.get("about", "")
        app = self.apps.create({**{k: v for k, v in fields.items() if k != "id"}, "slug": slug, "state": "asleep" if self.control.can(fields) else "on"})
        if reading:
            self.apps.store_reading(app["id"], reading)
        await self.control.apply(app)
        self.activity.add(
            who, f"Plugged in {app['name']}.", app["slug"], undo=("app", {"id": app["id"], "did": "add"}),
            kind="plugway.app.created", obj=f"app:{app['id']}", title=app["name"],
        )
        return app

    # ---------------------------------------------------------------- changing

    async def change(self, ref: int | str, new: dict[str, Any], who: Actor, text: str = "") -> dict[str, Any]:
        app = self.apps.get(ref)
        fields = self._columns(new, app, who)
        if new.get("mode") is not None and new["mode"] != app["mode"]:
            fields |= self._mode({**app, **fields}, new["mode"], bool(new.get("confirm")), who)
        elif not self.control.can({**app, **fields}) and app["mode"] in ("off", "on_demand"):
            raise Conflict(f"Without a power unit {app['name']} can't be {MODE_SAID[app['mode']]}. Choose always on or hide it from agents first.")
        fields = {k: v for k, v in fields.items() if app[k] != v}
        moved = bool(set(fields) & set(ADDRESS))
        reading = None
        if moved and app["state"] in ("on", "down") and not new.get("force"):
            reading = await self._read({**app, **fields})
            twins.by_answer(reading, self.apps, app["id"], who)
        return await self._save(app, fields, who, text, moved, reading)

    async def _save(self, app: dict[str, Any], fields: dict[str, Any], who: Actor, text: str = "", moved: bool = False,
                    reading: dict[str, Any] | None = None, kind: str = "plugway.app.updated") -> dict[str, Any]:
        if self.apps.find(app["id"]) is not app:
            raise NotFound("The app was removed meanwhile.")
        if not fields:
            return app
        before = {k: app[k] for k in fields}
        self.apps.save(app["id"], **fields)
        if moved:
            await self.upstream.close_app(app["id"])
        if reading:
            self.apps.store_reading(app["id"], reading)
        if moved or {"mode", "held", "unit"} & set(fields):
            await self.control.apply(app)
        if not text:
            what = list(dict.fromkeys(s for k in fields if (s := SAID.get(k, k))))
            text = f"{app['name']} is now {MODE_SAID[fields['mode']]}." if "mode" in fields else f"Changed {app['name']} ({', '.join(what)})."
        self.activity.add(
            who, text, app["slug"], undo=("app", {"id": app["id"], "did": "change", "before": before, "after": fields}),
            kind=kind, obj=f"app:{app['id']}", title=app["name"],
        )
        return app

    async def connect(self, ref: int | str, who: Actor) -> dict[str, Any]:
        app = self.apps.get(ref)
        if app["mode"] != "disconnected":
            return app
        mode = app["mode_before"] or "always"
        if mode in ("off", "on_demand") and not self.control.can(app):
            mode = "always"
        if mode == "always":
            self.may_start(app, who)
        return await self._save(app, {"mode": mode, "mode_before": None}, who, f"Switched {app['name']} on for agents.")

    async def disconnect(self, ref: int | str, who: Actor) -> dict[str, Any]:
        app = self.apps.get(ref)
        if app["mode"] == "disconnected":
            return app
        self.approvals.expire("app_id=?", app["id"])
        return await self._save(app, {"mode": "disconnected", "mode_before": app["mode"], "held": 0}, who, f"Hid {app['name']} from agents.")

    async def power(self, ref: int | str, on: bool, confirm: bool, who: Actor) -> dict[str, Any]:
        """Starts or stops its server. An app that was always on and is switched off by hand is off until it is switched on again."""
        app = self.apps.get(ref)
        if app["mode"] == "disconnected":
            raise Conflict(f"{app['name']} is hidden from agents. Switch it on for them first.")
        if not self.control.can(app):
            raise Conflict(f"Plugway can't start or stop {app['name']}. Link it to a power unit first, or hide it from agents instead.")
        if on:
            self.may_start(app, who)
            fields = {"mode": "always", "mode_before": None} if app["mode_before"] == "always" else {"held": int(app["mode"] != "always")}
        else:
            self._outside(app, confirm)
            fields = {"mode": "off", "mode_before": "always", "held": 0} if app["mode"] == "always" else {"held": 0}
        fields = {k: v for k, v in fields.items() if app[k] != v}
        text = f"Switched {app['name']} {'on' if on else 'off'}."
        pkind = "plugway.app.started" if on else "plugway.app.stopped"
        if fields:
            await self._save(app, fields, who, text, kind=pkind)
        if on and self.control.state(app) != "on":
            if not fields:
                self.control.wake_soon(app)
            self.apps.set_state(app["id"], "waking")
        elif not on and self.control.state(app) in ("on", "waking", "down"):
            await self.control.sleep(app)
            if not fields:
                self.activity.add(who, text, app["slug"], kind=pkind, obj=f"app:{app['id']}", title=app["name"])
        return app

    async def refresh(self, ref: int | str, who: Actor) -> tuple[dict[str, Any], list[str], list[str]]:
        app = self.apps.get(ref)
        if app["mode"] == "disconnected":
            raise Conflict(f"{app['name']} is hidden from agents. Switch it on for them first.")
        if self.control.state(app) in ("asleep", "off") and (app["transport"] == "http" or app["wake_rule"] == "ask"):
            raise Conflict(f"{app['name']} is {self.control.state(app)}. Switch it on first, then refresh.")
        added, removed = self.apps.store_reading(app["id"], await self._read(app))
        return app, added, removed

    # ---------------------------------------------------------------- the trash

    async def remove(self, ref: int | str, who: Actor) -> None:
        app = self.apps.get(ref)
        await self._to_trash(app)
        self.activity.add(
            who, f"Unplugged {app['name']}.", app["slug"], undo=("app", {"id": app["id"], "did": "remove"}),
            kind="plugway.app.deleted", obj=f"app:{app['id']}", title=app["name"],
        )

    async def _to_trash(self, app: dict[str, Any]) -> None:
        self.apps.save(app["id"], quiet=True, removed_at=self.clock())
        self.approvals.expire("app_id=?", app["id"])
        self.control.stop_waking(app)
        self.apps.changed()
        await self.upstream.close_app(app["id"])

    def trashed(self, app_id: int) -> dict[str, Any]:
        app = self.apps.rows.get(app_id)
        if not app or not app["removed_at"]:
            raise NotFound("There is no such app in the trash.")
        return app

    async def restore(self, app_id: int, who: Actor) -> dict[str, Any]:
        app = self.trashed(app_id)
        await self._from_trash(app, who)
        self.activity.add(
            who, f"Plugged {app['name']} back in.", app["slug"], undo=("app", {"id": app_id, "did": "add"}),
            kind="plugway.app.restored", obj=f"app:{app_id}", title=app["name"],
        )
        return app

    async def _from_trash(self, app: dict[str, Any], who: Actor) -> None:
        if app["transport"] == "stdio":
            who.need_person("bring back an app that runs a command")
        if self.apps.find(app["slug"]):
            slug = self.apps.free_slug(app["slug"])
            self.apps.rename(app["id"], slug)
        self.apps.save(app["id"], quiet=True, removed_at=None)
        self.apps.changed()
        await self.control.apply(app)

    def purge(self, app_id: int, who: Actor) -> None:
        app = self.trashed(app_id)
        with self.apps.db.tx():
            self.apps.forget(app_id)
            self.activity.add(
                who, f"Deleted {app['name']} for good.",
                kind="plugway.app.purged", obj=f"app:{app_id}", title=app["name"],
            )

    def empty_old(self) -> None:
        for app in self.apps.trash():
            if self.clock() - app["removed_at"] > TRASH_DAYS * 86400:
                self.apps.forget(app["id"])

    def trash_out(self) -> list[dict[str, Any]]:
        return [{"id": a["id"], "slug": a["slug"], "name": a["name"], "color": a["color"], "removed_at": iso(a["removed_at"]),
                 "gone_at": iso(a["removed_at"] + TRASH_DAYS * 86400)} for a in self.apps.trash()]

    # ---------------------------------------------------------------- undo

    def _undo(self, plan: dict[str, Any], who: Actor) -> None:
        app = self.apps.rows.get(plan["id"])
        if not app or bool(app["removed_at"]) != (plan["did"] == "remove"):
            raise Conflict(CHANGED)
        if plan["did"] == "remove":
            if app["transport"] == "stdio":
                who.need_person("bring back an app that runs a command")
            self.control.tasks.spawn(self._from_trash(app, who))
            return
        if plan["did"] == "add":
            if who.via == "mcp":            # by the tool remove_app it asks as well
                who.need_person(f"unplug {app['name']}", askable=True)
            self.control.tasks.spawn(self._to_trash(app))
            return
        before, after = plan["before"], plan["after"]
        if any(app[k] != v for k, v in after.items()):
            raise Conflict(CHANGED)
        moved = bool(set(before) & set(ADDRESS))
        if moved:
            who.need_person("put an address, a command or a key back")
        if before.get("wake_rule") == "auto":
            who.need_person("let an app wake without asking", askable=True)
        if before.get("mode") == "always" or before.get("held"):
            self.may_start({**app, **before}, who)
        mode = before.get("mode", app["mode"])
        if mode in ("off", "on_demand") and not self.control.can({**app, **before}):
            raise Conflict(CHANGED)
        self.apps.save(app["id"], **before)
        self.control.tasks.spawn(self._settle(app, moved))

    async def _settle(self, app: dict[str, Any], moved: bool) -> None:
        if moved:
            await self.upstream.close_app(app["id"])
        await self.control.apply(app)
