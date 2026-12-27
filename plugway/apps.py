"""The registry: every app that is plugged in, its last known tools, and how both look in the API.

Rows are kept in memory and written through to the database, so everything runs on the event loop and other modules change
an app only with `save` and `set_state`."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from hashlib import sha256
from typing import Any, Callable, Iterable

from .bus import Bus
from .catalog import color_for
from .db import DB, NotFound, iso, jdump, jload
from .foreign import as_line, whole
from .kinds import kind_of
from .secret import Redactor, Vault, secret_args
from .tokens import tokens, tool_tokens

BUILTIN = "plugway"
LONGEST_NAME = 128          # of a tool
TRASH_DAYS = 30
PASSING = {"state", "state_since", "error", "held", "wake_ms", "latency_ms", "last_call_at", "stopped_by_us"}    # not worth a new index


@dataclass(frozen=True, slots=True)
class Tool:
    app_id: int
    app: str
    name: str
    title: str
    description: str
    schema: dict[str, Any]
    kind: str
    tokens: int

    @property
    def ref(self) -> str:
        return f"{self.app}.{self.name}"


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30].strip("-") or "app"
    return f"app-{s}" if s.isdigit() or s == BUILTIN else s


def first_words(text: str, limit: int = 140) -> str:
    """The first sentence or two of an app's own instructions, as one plain line."""
    text = re.sub(r"\s+", " ", re.sub(r"[#*`>_]+", "", (text or "").strip().split("\n\n")[0])).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("; "))
    return cut[:end + 1] if end > limit * 0.35 else cut.rsplit(" ", 1)[0].rstrip(",;:") + "…"


def told(app: dict[str, Any], detail: str) -> str:
    """An error about an app as a sentence: "It refused the key." → "Texloft refused the key."."""
    for start, named in (("It ", f"{app['name']} "), ("Its ", f"{app['name']}'s ")):
        if detail.startswith(start):
            return named + detail[len(start):]
    return f"{app['name']}: {detail}"


class Apps:
    def __init__(self, db: DB, bus: Bus, vault: Vault, redactor: Redactor, clock: Callable[[], float] = time.time) -> None:
        self.db, self.bus, self.vault, self.redactor, self.clock = db, bus, vault, redactor, clock
        self.version = 0                    # grows whenever tools, notes or connections change; caches look at it
        self.rows: dict[int, dict[str, Any]] = {}
        self._tools: dict[int, dict[str, Tool]] = {}
        # filled in by app.py, because calls and power are built on top of the registry
        self.counts: Callable[[int | None], dict[int, tuple[int, int]]] = lambda app_id: {}
        self.power: Callable[[dict[str, Any]], dict[str, Any]] = lambda app: {"kind": "none", "unit": None, "can": False}
        self.sleeps_at: Callable[[dict[str, Any]], float | None] = lambda app: None
        self.on_trouble: Callable[[dict[str, Any], str], None] = lambda app, kind: None      # kind: down | back
        for row in db.q("SELECT * FROM apps"):
            self._keep(row)
        for app_id in self.rows:
            self._load_tools(app_id)

    def _keep(self, row: dict[str, Any]) -> dict[str, Any]:
        self.rows[row["id"]] = row
        self.redactor.know(row["id"], [self.vault.open(row["secret"]), *self.vault.open_json(row["env"]).values(),
                                       *secret_args(jload(row["args"], []))])
        return row

    def _load_tools(self, app_id: int) -> None:
        slug = self.rows[app_id]["slug"]
        self._tools[app_id] = {t["name"]: Tool(app_id, slug, t["name"], t["title"], t["description"], jload(t["schema"], {}), t["kind"],
                                               t["tokens"])
                               for t in self.db.q("SELECT * FROM tools WHERE app_id=? ORDER BY position", (app_id,))}

    # ---------------------------------------------------------------- looking up

    def all(self) -> list[dict[str, Any]]:
        return sorted((a for a in self.rows.values() if not a["removed_at"]), key=lambda a: a["name"].lower())

    def connected(self) -> list[dict[str, Any]]:
        return [a for a in self.all() if a["mode"] != "disconnected"]

    def trash(self) -> list[dict[str, Any]]:
        return sorted((a for a in self.rows.values() if a["removed_at"]), key=lambda a: -a["removed_at"])

    def find(self, ref: int | str) -> dict[str, Any] | None:
        """An app that is plugged in, by id or slug."""
        ref = str(ref).strip()
        if ref.isdecimal() and len(ref) < 19:
            a = self.rows.get(int(ref))
            return a if a and not a["removed_at"] else None
        return next((a for a in self.rows.values() if a["slug"] == ref.lower() and not a["removed_at"]), None)

    def get(self, ref: int | str) -> dict[str, Any]:
        a = self.find(ref)
        if not a:
            raise NotFound("There is no app with that name.")
        return a

    def tools(self, app_id: int) -> list[Tool]:
        return list(self._tools.get(app_id, {}).values())

    def tool(self, app_id: int, name: str) -> Tool | None:
        return self._tools.get(app_id, {}).get(name)

    # ---------------------------------------------------------------- changing

    def free_slug(self, name: str) -> str:
        slug = base = slugify(name)
        n = 2
        while self.find(slug):
            slug, n = f"{base}-{n}", n + 1
        return slug

    def create(self, fields: dict[str, Any]) -> dict[str, Any]:
        t = self.clock()
        row = {"color": color_for(fields["slug"]), **fields, "created_at": t, "state_since": t}
        app_id = self.db.insert("apps", row)
        self._keep(self.db.one("SELECT * FROM apps WHERE id=?", (app_id,)) or {})
        self._tools[app_id] = {}
        self.changed()
        return self.rows[app_id]

    def save(self, app_id: int, quiet: bool = False, **fields: Any) -> dict[str, Any]:
        """Changes columns of an app. `quiet`: nobody needs to hear about it (counters, times)."""
        row = self.rows[app_id]
        self.db.update("apps", app_id, fields)
        row.update(fields)
        if {"secret", "env", "args"} & set(fields):
            self._keep(row)
        if not quiet:
            if set(fields) - PASSING:
                self.version += 1
            self.publish(row)
        return row

    def set_state(self, app_id: int, state: str, error: str | None = None) -> None:
        """The one place where an app's state changes: on, asleep, waking, off, down or disconnected."""
        app = self.rows[app_id]
        error = self.redactor.own(app_id, error) if error else None
        if (app["state"], app["error"]) == (state, error):
            return
        was = app["state"]
        self.save(app_id, state=state, error=error, **({"state_since": self.clock()} if state != was else {}))
        if state == "down" and was != "down":
            self.on_trouble(app, "down")
        elif was == "down" and state == "on":
            self.on_trouble(app, "back")

    def rename(self, app_id: int, slug: str) -> None:
        """Another slug, for an app that comes back while its old one is taken."""
        self.save(app_id, quiet=True, slug=slug)
        self._load_tools(app_id)

    def forget(self, app_id: int) -> None:
        """Gone for good, key included."""
        with self.db.tx():
            self.db.x("DELETE FROM policies WHERE app_id=?", (app_id,))
            self.db.x("DELETE FROM apps WHERE id=?", (app_id,))

            def finish() -> None:
                self.rows.pop(app_id, None)
                self._tools.pop(app_id, None)
                self.redactor.forget(app_id)
                self.changed()

            self.db.after(finish)

    def store_reading(self, app_id: int, reading: dict[str, Any]) -> tuple[list[str], list[str]]:
        """Keeps what an app just said about itself. Returns the names of tools that are new and that are gone."""
        app = self.rows[app_id]
        clean = lambda text, limit: self.redactor.own(app_id, str(text or ""))[:limit]      # noqa: E731
        new: dict[str, Tool] = {}
        for t in reading["tools"]:
            name = t["name"]
            if not name or len(name) > LONGEST_NAME or as_line(name) != name or clean(name, LONGEST_NAME) != name:
                continue                    # nobody could call it by such a name, or it would be more than a name
            hints = t.get("annotations") if isinstance(t.get("annotations"), dict) else {}
            try:
                schema = self.redactor.own_in(app_id, whole(t["inputSchema"]))
            except (KeyError, ValueError):
                schema = None
            schema = schema if isinstance(schema, dict) else {"type": "object"}
            about = clean(t.get("description"), 20_000)
            title = clean(t.get("title") or hints.get("title"), 200)
            new[name] = Tool(app_id, app["slug"], name, title, about, schema, kind_of(name, hints), tool_tokens(name, about, schema))
        old = self._tools.get(app_id, {})
        guide = clean(reading["guide"], 60_000)
        with self.db.tx():
            if new != old or list(new) != list(old):
                self.db.x("DELETE FROM tools WHERE app_id=?", (app_id,))
                for i, t in enumerate(new.values()):
                    self.db.insert("tools", {"app_id": app_id, "name": t.name, "title": t.title, "description": t.description,
                                             "schema": jdump(t.schema), "kind": t.kind, "tokens": t.tokens, "position": i})
            fields: dict[str, Any] = {"guide": guide, "server": server_mark(reading), "refreshed_at": self.clock()}
            if app["about_by"] == "app":
                fields["about"] = first_words(guide)
            self._tools[app_id] = new
            self.save(app_id, **fields)
        return [n for n in new if n not in old], [n for n in old if n not in new]

    # ---------------------------------------------------------------- telling

    def changed(self) -> None:
        self.version += 1
        self.bus.publish("apps")

    def publish(self, app: dict[str, Any]) -> None:
        if not app["removed_at"]:
            self.bus.publish("app", {"app": self.out(app)})

    def direct_tokens(self, app: dict[str, Any], only: Iterable[Tool] | None = None) -> int:
        """What an app costs an agent that is connected to it directly: its tools and its instructions."""
        return sum(t.tokens for t in (self.tools(app["id"]) if only is None else only)) + tokens(app["guide"])

    def out(self, app: dict[str, Any], counts: dict[int, tuple[int, int]] | None = None) -> dict[str, Any]:
        calls, errors = (self.counts(app["id"]) if counts is None else counts).get(app["id"], (0, 0))
        key = self.vault.open(app["secret"])
        return {
            "id": app["id"], "slug": app["slug"], "name": app["name"], "about": app["about"], "color": app["color"],
            "transport": app["transport"], "url": app["url"], "auth": app["auth"], "header_name": app["header_name"],
            "has_key": bool(key), "key_tail": key[-4:] if len(key) >= 12 else "",
            "command": app["command"], "args": self.redactor.hide_args(jload(app["args"], [])),
            "env_names": sorted(self.vault.open_json(app["env"])),
            "state": app["state"], "state_since": iso(app["state_since"]), "error": app["error"], "latency_ms": app["latency_ms"],
            "mode": app["mode"], "wake_rule": app["wake_rule"], "idle_minutes": app["idle_minutes"], "held": bool(app["held"]),
            "sleeps_at": iso(self.sleeps_at(app)), "wake_ms": app["wake_ms"], "power": self.power(app),
            "outside_use": bool(app["outside_use"]), "outside_note": app["outside_note"], "note": app["note"],
            "tools": len(self._tools.get(app["id"], {})), "tokens_direct": self.direct_tokens(app),
            "refreshed_at": iso(app["refreshed_at"]), "last_call_at": iso(app["last_call_at"]),
            "calls_24h": calls, "errors_24h": errors, "builtin": False}


def server_mark(reading: dict[str, Any]) -> str:
    """Changes when the app was updated, so its tools are read again."""
    return f"{reading['server']} {reading['version']} {sha256(reading['guide'].encode()).hexdigest()[:12]}".strip()


def for_key(app: dict[str, Any]) -> dict[str, Any]:
    """An app as a key may see it: nothing about the value of its secret."""
    return {**app, "key_tail": ""}
