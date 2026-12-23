"""Import: what `plugway scan` found in the agents' settings on each computer, and plugging it in.

Whatever can hold a secret (keys, environment, command arguments, the address) is kept encrypted, apart from the rest, and
is forgotten after a day."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from .actor import Actor
from .addresses import LOOPBACK, Place, host_of, place, server_names
from .apps import Apps
from .bus import Bus
from .db import DB, Invalid, NotFound, PlugwayError, iso, jdump, jload
from .ops import Ops
from .secret import MASK, Redactor, Vault, secret_in_url

KEEP_S = 86400.0
MOST_MACHINES, MOST_ENTRIES = 30, 1000
AGENTS = ("claude-code", "codex", "gemini", "antigravity", "opencode")


@dataclass
class Found:
    """One MCP server in one agent's settings."""

    entry: dict[str, Any]           # as it was stored, secrets left out
    secret: dict[str, Any] | None   # url, args, env and key; None once they are forgotten
    status: str                     # new | plugged | plugway | unsupported
    app: dict[str, Any] | None
    same: Any                       # equal for entries that lead to the same app


class Importer:
    def __init__(self, db: DB, bus: Bus, apps: Apps, ops: Ops, vault: Vault, redactor: Redactor, names: Iterable[str],
                 own_urls: Iterable[str], clock: Callable[[], float] = time.time) -> None:
        self.db, self.bus, self.apps, self.ops = db, bus, apps, ops
        self.vault, self.redactor, self.clock = vault, redactor, clock
        self.names, self.own_urls = tuple(names), tuple(own_urls)       # how the server and its /mcp are reached

    # ---------------------------------------------------------------- the report

    def report(self, name: str, system: str, agents: list[dict[str, Any]]) -> dict[str, Any]:
        name = " ".join(name.split())[:60]
        if not name:
            raise Invalid("Say which computer this is.")
        if any(a["agent"] not in AGENTS for a in agents):
            raise Invalid(f"The agents are {', '.join(AGENTS)}.")
        if sum(len(a["entries"]) for a in agents) > MOST_ENTRIES:
            raise Invalid(f"That's more than {MOST_ENTRIES} entries.")
        secrets: dict[str, Any] = {}
        clean = []
        for i, a in enumerate(agents):
            entries = []
            for j, e in enumerate(a["entries"]):
                entry, secret = self._apart(e)
                entries.append(entry)
                if secret:
                    secrets[f"{i}.{j}"] = secret
            clean.append({"agent": a["agent"], "path": a["path"][:300], "entries": entries})
        fields = {"os": system[:20], "seen_at": self.clock(), "agents": jdump(clean), "secrets": self.vault.lock_json(secrets)}
        old = self.db.val("SELECT id FROM machines WHERE name=? COLLATE NOCASE", (name,))
        if old:
            self.db.update("machines", old, fields)
        elif self.db.val("SELECT COUNT(*) FROM machines") >= MOST_MACHINES:
            raise Invalid(f"There are {MOST_MACHINES} computers already. Forget one first.")
        machine_id = old or self.db.insert("machines", {"name": name, **fields})
        self.bus.publish("apps")
        return self._row(machine_id)

    def _apart(self, e: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """(what may be shown, what must stay secret)."""
        why, url = e["why"].strip()[:300], e["url"].strip()
        if e["transport"] == "http" and not why and (part := secret_in_url(url)):
            why = f"its key is part of the address ({part}); plug it in by hand and put the key in the key field"
        if e["transport"] == "sse" and not why:
            why = "it uses the old SSE transport, which Plugway doesn't speak"
        shown_url = re.sub(r"(?<==)[^&]+|(?<=//)[^/@]*(?=@)", MASK, url) if secret_in_url(url) else self.redactor.scrub(url)
        shown_args = self.redactor.hide_args(e["args"])
        entry = {"name": e["name"][:120], "transport": e["transport"], "url": shown_url, "command": e["command"], "args": shown_args,
                 "env_names": sorted(e["env"]), "auth": e["auth"], "header_name": e["header_name"], "has_key": bool(e["key"] or e["env"]),
                 "why": why, "disabled": e["disabled"]}
        hidden = shown_url != url or shown_args != e["args"] or entry["has_key"]
        return {**entry, "sealed": hidden}, {k: e[k] for k in ("url", "args", "env", "key")} if hidden else None

    def forget_old(self) -> None:
        self.db.x("UPDATE machines SET secrets=NULL WHERE seen_at<? AND secrets IS NOT NULL", (self.clock() - KEEP_S,))

    def _row(self, machine_id: int) -> dict[str, Any]:
        self.forget_old()
        row = self.db.one("SELECT * FROM machines WHERE id=?", (machine_id,))
        if not row:
            raise NotFound("There is no such computer.")
        return row

    def delete(self, machine_id: int) -> None:
        self._row(machine_id)
        self.db.x("DELETE FROM machines WHERE id=?", (machine_id,))

    # ---------------------------------------------------------------- comparing with what is plugged in

    def _here(self, machine: dict[str, Any], reached_by: str) -> frozenset[str]:
        return server_names(*self.names, machine["name"], reached_by)

    def _found(self, machine: dict[str, Any], here: frozenset[str]) -> list[tuple[dict[str, Any], list[Found]]]:
        """Every agent's settings file with its entries, each compared with the apps as they are now."""
        secrets = self.vault.open_json(machine["secrets"])
        apps, own = self.apps.all(), {place(u, here) for u in self.own_urls}
        out = []
        for i, a in enumerate(jload(machine["agents"], [])):
            found = []
            for j, e in enumerate(a["entries"]):
                secret = secrets.get(f"{i}.{j}") if e["sealed"] else {"url": e["url"], "args": e["args"], "env": {}, "key": ""}
                found.append(self._judge(e, secret, apps, here, own))
            out.append((a, found))
        return out

    def _judge(self, e: dict[str, Any], secret: dict[str, Any] | None, apps: list[dict[str, Any]], here: frozenset[str],
               own: set[Place | None]) -> Found:
        if e["transport"] == "stdio":
            args = (secret or e)["args"]
            same: Any = ("stdio", os.path.basename(e["command"]), tuple(args), tuple(e["env_names"]))
            app = next((a for a in apps if a["transport"] == "stdio" and self._same_command(e, a)), None)
        else:
            same = place((secret or e)["url"], here)
            app = next((a for a in apps if a["transport"] == "http" and same and place(a["url"], here) == same), None)
        status = "plugway" if same and same in own else "plugged" if app else "unsupported" if e["why"] else "new"
        return Found(e, secret, status, app if status == "plugged" else None, same)

    def _same_command(self, e: dict[str, Any], app: dict[str, Any]) -> bool:
        theirs, mine = e["args"], self.redactor.hide_args(jload(app["args"], []))
        # a hidden part stands for anything: secrets are never compared
        alike = len(theirs) == len(mine) and all(
            a == b or (MASK in a and re.fullmatch(".*".join(map(re.escape, a.split(MASK))), b, re.DOTALL)) for a, b in zip(theirs, mine))
        return (alike and os.path.basename(app["command"]) == os.path.basename(e["command"])
                and set(e["env_names"]) <= set(self.vault.open_json(app["env"])))

    # ---------------------------------------------------------------- showing

    def list(self, reached_by: str) -> list[dict[str, Any]]:
        self.forget_old()
        return [self.out(m, reached_by) for m in self.db.q("SELECT * FROM machines ORDER BY seen_at DESC")]

    def out(self, machine: dict[str, Any], reached_by: str) -> dict[str, Any]:
        agents = []
        for a, found in self._found(machine, self._here(machine, reached_by)):
            connected = any(f.status == "plugway" for f in found)
            others = any(f.status != "plugway" and not f.entry["disabled"] for f in found)
            agents.append({"agent": a["agent"], "path": a["path"], "state": "separate" if not connected else "mixed" if others else "plugged",
                           "entries": [self._entry_out(f) for f in found]})
        return {"id": machine["id"], "name": machine["name"], "os": machine["os"], "seen_at": iso(machine["seen_at"]), "agents": agents}

    @staticmethod
    def _entry_out(f: Found) -> dict[str, Any]:
        e = f.entry
        return {"name": e["name"], "transport": e["transport"], "url": e["url"], "command": " ".join([e["command"], *e["args"]]).strip(),
                "has_key": e["has_key"] and f.secret is not None, "status": f.status, "app": f.app["slug"] if f.app else None,
                "why": e["why"] or None}

    # ---------------------------------------------------------------- plugging in

    async def add(self, machine_id: int, wanted: list[tuple[str, str]], who: Actor,
                  reached_by: str) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
        """(apps plugged in, [{name, why}] of what wasn't). The same address in several agents becomes one app."""
        machine = self._row(machine_id)
        by_agent = self._found(machine, self._here(machine, reached_by))
        added: list[dict[str, Any]] = []
        skipped: list[dict[str, str]] = []
        groups: dict[Any, list[Found]] = {}
        for agent, name in dict.fromkeys(wanted):
            same_name = [f for a, found in by_agent if a["agent"] == agent for f in found if f.entry["name"] == name]
            f = next((f for f in same_name if f.status == "new"), same_name[0] if same_name else None)
            if f is None:
                skipped.append({"name": name, "why": f"{machine['name']} didn't report it."})
            elif f.status != "new":
                skipped.append({"name": name, "why": self._why_not(f)})
            else:
                groups.setdefault(f.same or id(f), []).append(f)
        for group in groups.values():
            app, why = await self._plug_in(sorted(group, key=lambda f: not f.entry["has_key"]), who, machine["name"])
            if app:
                added.append(app)
            else:
                skipped.append({"name": group[0].entry["name"], "why": why})
        return added, skipped

    @staticmethod
    def _why_not(f: Found) -> str:
        if f.app:
            return f"It is already plugged in as {f.app['name']}."
        return "That's Plugway itself." if f.status == "plugway" else f.entry["why"][:1].upper() + f.entry["why"][1:].rstrip(".") + "."

    async def _plug_in(self, group: list[Found], who: Actor, machine: str) -> tuple[dict[str, Any] | None, str]:
        """Tries the entries that lead to the same app until one works."""
        why = ""
        for f in group:
            e, secret = f.entry, f.secret
            if secret is None:
                why = why or "Its key was forgotten after 24 hours. Run plugway scan there again."
                continue
            new = {"name": _title(e["name"]), "transport": e["transport"]}
            if e["transport"] == "stdio":
                new |= {"command": e["command"], "args": secret["args"], "env": secret["env"]}
            else:
                new |= {"url": secret["url"], "auth": e["auth"], "header_name": e["header_name"], "key": secret["key"]}
            try:
                return await self.ops.add(new, who), ""
            except PlugwayError as error:
                why = error.detail.removeprefix(f"{new['name']}: ")         # the list of what was left out names it already
                if e["transport"] == "http" and host_of(secret["url"]) in LOOPBACK:
                    why += (f" On {machine} that address means {machine} itself. If the app runs there, plug it in by an address "
                            "this server can reach.")
        return None, why


def _title(name: str) -> str:
    """`my-notes@project` → `My notes`."""
    words = re.sub(r"[-_\s]+", " ", name.split("@")[0]).strip() or name
    return words[:1].upper() + words[1:]
