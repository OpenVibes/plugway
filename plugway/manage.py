"""Plugway's own tools: the built-in app `plugway`, for keys with the scope `full`. They cost nothing in an agent's tool
list; find_tools finds them and call runs them. Another module adds its own with `Manage.add`."""

from __future__ import annotations

import inspect
from typing import Any, Awaitable, Callable

from .activity import CHANGED, Activity
from .actor import Actor
from .apps import BUILTIN, Apps, Tool
from .bus import Bus
from .calls import Calls
from .db import Conflict, Invalid
from .ops import Ops
from .policies import ORDER
from .profiles import Profiles
from .tokens import tool_tokens
from .usage import usage
from .welcome import OWN_WORDS, Welcome

Handler = Callable[[Actor, dict[str, Any]], str | Awaitable[str]]
STR, INT, BOOL = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
APP = {**STR, "description": "The app's short name, e.g. texloft"}
MODE = {"type": "string", "enum": ["always", "on_demand", "off", "disconnected"]}
CONFIRM = {**BOOL, "description": "Needed when other things than agents use the app"}


def schema(required: str = "", **props: Any) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required.split(), "additionalProperties": False}


class Manage:
    def __init__(self, apps: Apps, ops: Ops, profiles: Profiles, activity: Activity, calls: Calls, welcome: Welcome, bus: Bus, tz: str) -> None:
        self.apps, self.ops, self.profiles, self.activity = apps, ops, profiles, activity
        self.calls, self.welcome, self.bus, self.tz = calls, welcome, bus, tz
        self.handlers: dict[str, Handler] = {}
        activity.undoers["instructions"] = self._undo_instructions
        self._add_all()

    def add(self, name: str, description: str, kind: str, takes: dict[str, Any], run: Handler) -> None:
        """Makes one management tool. `run(actor, arguments)` returns text; errors are PlugwayError."""
        self.handlers[name] = run
        self.profiles.policies.builtin[name] = Tool(0, BUILTIN, name, "", description, takes, kind, tool_tokens(name, description, takes))
        self.apps.version += 1                      # the search index is made again

    async def run(self, name: str, actor: Actor, args: dict[str, Any]) -> str:
        out = self.handlers[name](actor, args)
        return await out if inspect.isawaitable(out) else out

    def _add_all(self) -> None:
        add = self.add
        add("list_apps", "List every app with its mode, state, wake rule and cost in tokens.", "read", schema(), self._list_apps)
        add("add_app", "Plug in an app by the address of its MCP server.", "write",
            schema("name url", name=STR, url={**STR, "description": "e.g. http://127.0.0.1:8950/mcp"}, key=STR,
                   header_name={**STR, "description": "Only when the key isn't sent as a bearer token"}, about=STR, note=STR, mode=MODE, unit=STR),
            self._add_app)
        add("update_app", "Change an app's name, description, address, key, wake rule, quiet minutes or power unit.", "write",
            schema("app", app=APP, name=STR, about=STR, url=STR, key=STR, header_name=STR, color=STR, unit=STR, idle_minutes=INT,
                   wake_rule={"type": "string", "enum": ["auto", "ask"]}), self._update_app)
        add("remove_app", "Unplug an app. It stays in the trash for 30 days.", "danger", schema("app", app=APP), self._remove_app)
        add("connect_app", "Let agents see a hidden app again.", "write", schema("app", app=APP), self._connect)
        add("disconnect_app", "Hide an app from all agents without stopping its server.", "write", schema("app", app=APP), self._disconnect)
        add("power_app", "Switch an app's server on or off.", "write", schema("app on", app=APP, on=BOOL, confirm=CONFIRM), self._power)
        add("set_power_mode", "Choose when an app runs: always, on_demand (off until it's needed) or off.", "write",
            schema("app mode", app=APP, mode=MODE, confirm=CONFIRM), self._mode)
        add("set_instructions", f"Replace the user's standing instructions, which every agent reads first. At most {OWN_WORDS} words.", "write",
            schema("text", text=STR), self._set_instructions)
        add("set_app_note", "Set the user's note about an app, which every agent sees next to it.", "write", schema("app note", app=APP, note=STR),
            self._set_note)
        add("set_policy", "Set whether a tool is allowed, asks the user first or is blocked, in one profile. Looser rules need the user's yes.",
            "write", schema("tool policy", tool={**STR, "description": "app.tool"}, policy={"type": "string", "enum": [*ORDER, "default"]},
                            profile={**STR, "description": "The profile's name; without it your own"}), self._set_policy)
        add("recent_calls", "Show the latest calls agents made, with errors.", "read",
            schema(app=STR, status={"type": "string", "enum": ["ok", "error", "refused", "waiting"]}, limit=INT), self._recent_calls)
        add("usage", "Show which tools are used most, fail, or were never used, and the tokens saved.", "read", schema(days=INT), self._usage)
        add("recent_activity", "Show the latest changes to Plugway: who changed what. The numbers are for undo.", "read", schema(limit=INT),
            self._recent_activity)
        add("undo", "Undo one change from recent_activity.", "write", schema("id", id=INT), self._undo)

    # ---------------------------------------------------------------- apps

    def _list_apps(self, who: Actor, args: dict[str, Any]) -> str:
        return "\n".join(f"- {a['slug']} ({a['name']}): {a['state']}, mode {a['mode']}, wakes {a['wake_rule']}, "
                         f"{len(self.apps.tools(a['id']))} tools, {self.apps.direct_tokens(a):,} tokens"
                         + (f". Error: {a['error']}" if a["error"] else "") for a in self.apps.all()) or "No apps are plugged in yet."

    async def _add_app(self, who: Actor, args: dict[str, Any]) -> str:
        app = await self.ops.add(self._with_auth(args), who)
        return f"Plugged in {app['name']} as {app['slug']}: {len(self.apps.tools(app['id']))} tools."

    async def _update_app(self, who: Actor, args: dict[str, Any]) -> str:
        app = await self.ops.change(args["app"], {k: v for k, v in self._with_auth(args).items() if k != "app"}, who)
        return f"Saved. {app['name']} is {app['state']}."

    @staticmethod
    def _with_auth(args: dict[str, Any]) -> dict[str, Any]:
        return {**args, "auth": "header"} if args.get("header_name") else args

    async def _remove_app(self, who: Actor, args: dict[str, Any]) -> str:
        await self.ops.remove(args["app"], who)
        return "Unplugged. It stays in the trash for 30 days."

    async def _connect(self, who: Actor, args: dict[str, Any]) -> str:
        app = await self.ops.connect(args["app"], who)
        return f"Agents can use {app['name']} again."

    async def _disconnect(self, who: Actor, args: dict[str, Any]) -> str:
        app = await self.ops.disconnect(args["app"], who)
        return f"{app['name']} is hidden from agents. Its server is left as it is."

    async def _power(self, who: Actor, args: dict[str, Any]) -> str:
        app = await self.ops.power(args["app"], args["on"], bool(args.get("confirm")), who)
        return f"{app['name']} is {app['state']}."

    async def _mode(self, who: Actor, args: dict[str, Any]) -> str:
        if args["mode"] == "disconnected":
            return await self._disconnect(who, args)
        app = await self.ops.change(args["app"], {"mode": args["mode"], "confirm": args.get("confirm")}, who)
        return f"{app['name']}'s mode is {app['mode']}. It is {app['state']}."

    async def _set_note(self, who: Actor, args: dict[str, Any]) -> str:
        app = await self.ops.change(args["app"], {"note": args["note"]}, who, "Changed the note about " + self.apps.get(args["app"])["name"] + ".")
        return f"Saved the note about {app['name']}."

    # ---------------------------------------------------------------- instructions and rules

    def save_instructions(self, who: Actor, text: str) -> dict[str, Any]:
        old = self.welcome.save(text)
        new = self.welcome.own()["text"]
        if new != old:
            self.activity.add(who, "Changed the instructions for agents.", undo=("instructions", {"before": old, "after": new}))
            self.bus.publish("profiles")
        return self.welcome.out()

    def _undo_instructions(self, plan: dict[str, Any], who: Actor) -> None:
        if self.welcome.own()["text"] != plan["after"]:
            raise Conflict(CHANGED)
        self.welcome.save(plan["before"])
        self.bus.publish("profiles")

    def _set_instructions(self, who: Actor, args: dict[str, Any]) -> str:
        return f"Saved: {self.save_instructions(who, args['text'])['words']} words."

    def _set_policy(self, who: Actor, args: dict[str, Any]) -> str:
        pid = who.key["profile_id"] if who.key else self.profiles.default()["id"]
        if name := args.get("profile"):
            pid = self.profiles.db.val("SELECT id FROM profiles WHERE name=? COLLATE NOCASE", (name,))
            if not pid:
                raise Invalid(f"There is no profile called {name[:60]}.")
        policy = None if args["policy"] == "default" else args["policy"]
        changed = self.profiles.set_policies(pid, [(args["tool"], policy)], who)
        return "Saved." if changed else "That was the rule already."

    # ---------------------------------------------------------------- looking back

    def _recent_calls(self, who: Actor, args: dict[str, Any]) -> str:
        got = self.calls.list(app=args.get("app", ""), status=args.get("status", ""), limit=_limit(args, 20))["calls"]
        return "\n".join(f"{c['at']} {c['agent'] or (c['key'] or {}).get('name', '')}: {c['ref']}({c['args']}) {c['status']} in {c['ms']} ms"
                         + (f". {c['message']}" if c["message"] else "") for c in got) or "No calls yet."

    async def _usage(self, who: Actor, args: dict[str, Any]) -> str:
        days = max(1, min(30, args.get("days", 7)))
        u = await usage(self.calls, self.apps, days, self.tz)
        return "\n".join([
            f"Last {days} days: {sum(d['calls'] for d in u['days']):,} calls, {sum(d['errors'] for d in u['days']):,} errors, "
            f"{u['sessions']:,} sessions, about {u['saved_tokens']:,} tokens saved.",
            "Most used: " + (", ".join(f"{t['ref']} ({t['calls']})" for t in u["tools"][:10]) or "nothing"),
            "Failing: " + (", ".join(f"{t['ref']} ({t['errors']})" for t in u["failing"][:10]) or "nothing"),
            f"Never used: {len(u['never'])} tools" + (", e.g. " + ", ".join(t["ref"] for t in u["never"][:10]) if u["never"] else "")])

    def _recent_activity(self, who: Actor, args: dict[str, Any]) -> str:
        return "\n".join(f"#{i['id']} {i['at']} {i['who']}: {i['text']}" + (" (can be undone)" if i["undoable"] else "")
                         for i in self.activity.list(limit=_limit(args, 20))["items"]) or "Nothing has changed yet."

    def _undo(self, who: Actor, args: dict[str, Any]) -> str:
        return f"Undone: {self.activity.undo(args['id'], who)['text']}"


def _limit(args: dict[str, Any], default: int) -> int:
    return max(1, min(100, args.get("limit", default)))
