"""From what an agent typed to the tool it meant. Forgiving about how a name is written, silent about what is hidden."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

from .agent_tools import listed_name
from .apps import BUILTIN, Apps, Tool
from .kinds import split_name
from .profiles import View

LONGEST = 200           # characters; no tool is called by a longer name, and comparing one with all tools would take seconds
BUILTIN_APP: dict[str, Any] = {"id": 0, "slug": BUILTIN, "name": "Plugway", "color": "#F2F0EA", "state": "on", "wake_rule": "auto"}


@dataclass(frozen=True)
class Wrong:
    """Why no tool could be picked. `rule`: because of a rule (NOT DONE), not a mistake (FAILED)."""

    text: str
    rule: bool = False


@dataclass(frozen=True)
class Scope:
    """What one key may reach right now."""

    view: View
    full: bool                      # the key may use Plugway's own management tools
    apps: Apps

    def app(self, ref: str) -> dict[str, Any] | Wrong:
        ref = ref.strip()[:LONGEST].lower()
        if ref == BUILTIN and self.full:
            return BUILTIN_APP
        app = self.apps.find(ref) or next((a for a in self.view.apps if a["name"].lower() == ref), None)
        if app and self.view.sees(app["id"]):
            return app
        if app and app["mode"] == "disconnected":
            return Wrong(f"{app['name']} is hidden from agents. Only the user can switch it on again.", rule=True)
        if app:
            return Wrong(f"{app['name']} isn't in your profile.", rule=True)
        near = _nearest(ref, [a["slug"] for a in self.view.apps], 3)
        return Wrong(f"There is no app called {ref[:60]}." + (f" Did you mean {' or '.join(near)}?" if near else " The apps tool lists them."))

    def tools(self, app: dict[str, Any]) -> list[Tool]:
        return list(self.view.policies.builtin.values()) if app["id"] == 0 else self.apps.tools(app["id"])

    def allowed(self, tool: Tool) -> bool:
        """Whether this key may see and call it at all (Ask counts as yes)."""
        there = self.full if tool.app_id == 0 else self.view.sees(tool.app_id)
        return there and self.view.policy(tool)[0] != "block"

    def every(self) -> list[Tool]:
        """All tools this key may call."""
        apps = [*self.view.apps, *([BUILTIN_APP] if self.full else [])]
        return [t for a in apps for t in self.tools(a) if self.allowed(t)]

    def resolve(self, name: str) -> Tool | Wrong:
        name = name.strip()
        if not name:
            return Wrong("Say which tool, as app.tool. find_tools finds one.")
        if len(name) > LONGEST:
            return Wrong("No tool has a name that long. find_tools finds one by what it does.")
        apps = [*self.view.apps, *([BUILTIN_APP] if self.full else [])]
        for sep in (".", "__", "/", ":"):
            slug, found, rest = name.partition(sep)
            app = self.app(slug) if found and rest else None
            if isinstance(app, dict):
                tool = _pick(self.tools(app), rest)
                return self._checked(tool) if tool else self._unknown(name, [t for t in self.tools(app) if self.allowed(t)], app)
            if app and app.rule:
                return app
        for t in (t for a in apps for t in self.tools(a)):
            if listed_name(t) == name:
                return self._checked(t)
        same = [t for a in apps if (t := _pick(self.tools(a), name))]
        if len(same) == 1:
            return self._checked(same[0])
        if open_ones := [t.ref for t in same if self.allowed(t)]:
            return Wrong(f"More than one app has a tool with this name. Say which one: {', '.join(open_ones[:5])}.")
        if same:
            return self._checked(same[0])
        return self._unknown(name, self.every())

    def _checked(self, tool: Tool) -> Tool | Wrong:
        if self.allowed(tool):
            return tool
        why = "this key may only read" if self.view.row["read_only"] and tool.kind != "read" else "the user blocked it for this key"
        return Wrong(f"{tool.ref} is not allowed: {why}. Don't try to reach the same thing another way.", rule=True)

    def _unknown(self, name: str, among: list[Tool], app: dict[str, Any] | None = None) -> Wrong:
        near = _nearest(name.lower(), [t.ref for t in among], 3)
        where = f"{app['name']} has no such tool" if app else f"There is no tool called {name[:80]}"
        return Wrong(f"{where}. Closest: {', '.join(near)}." if near else f"{where}. find_tools finds one by what it does.")


def _pick(tools: list[Tool], name: str) -> Tool | None:
    """The tool with this name; else the only one that is written the same but for case, dashes and underscores."""
    exact = next((t for t in tools if t.name == name), None)
    if exact:
        return exact
    want = "".join(split_name(name))
    close = [t for t in tools if "".join(split_name(t.name)) == want]
    return close[0] if len(close) == 1 and want else None


def _nearest(name: str, among: list[str], n: int) -> list[str]:
    tail = name.rpartition(".")[2]
    asked = set(split_name(tail))

    def score(ref: str) -> float:
        own = ref.lower().rpartition(".")[2]
        shared = len(asked & set(split_name(own))) / max(1, len(asked))
        return max(SequenceMatcher(None, name, ref.lower()).ratio(), SequenceMatcher(None, tail, own).ratio()) + 0.2 * shared

    ranked = sorted(((score(r), r) for r in among), key=lambda x: (-x[0], x[1]))
    return [r for s, r in ranked[:n] if s > 0.5]
