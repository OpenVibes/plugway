"""The one way from an agent to an app. Whatever door a call comes through (the call tool, a pin, direct mode), it passes the
same rules in the same order: name, policy, arguments, is the app there, permission, waking, sending, trimming, log."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .actor import Actor
from .answers import Answers
from .apps import Apps, Tool, told
from .approvals import Approvals, TooManyOpen
from .auth import Auth
from .calls import Calls
from .checks import BadArguments, as_object, checked
from .control import PowerControl, WakeFailed
from .db import Forbidden, NeedsPerson, PlugwayError
from .foreign import as_line
from .health import Health
from .names import BUILTIN_APP, Scope, Wrong
from .prefs import Prefs
from .profiles import Profiles
from .secret import MASK, Redactor, Vault
from .upstream import Upstream
from .wire import Answered, AppError, Unreachable

NOT_DONE, FAILED = "NOT DONE: ", "FAILED: "
Result = dict[str, Any]
log = logging.getLogger("plugway")


class Refused(Exception):
    """The action did not happen because of a rule or a person."""

    def __init__(self, text: str, status: str = "refused") -> None:
        super().__init__(text)
        self.text, self.status = text, status


class Failed(Exception):
    """It was tried, or couldn't even be tried, and went wrong."""


@dataclass(frozen=True)
class Caller:
    key: dict[str, Any]
    agent: str = ""

    @property
    def actor(self) -> Actor:
        return Actor(self.key["name"], "mcp", user_id=self.key["user_id"], key=self.key)


@dataclass
class Run:
    """One call on its way, for the log."""

    who: Caller
    scope: Scope
    app: dict[str, Any]
    tool: Tool
    args: dict[str, Any]
    reason: str
    at: float
    begun: float = 0.0              # when the app was asked
    took: float = 0.0
    notes: list[str] = field(default_factory=list)
    approval: dict[str, Any] | None = None

    @property
    def shown(self) -> dict[str, Any]:
        """The arguments as the log and the user may see them. Plugway's own tools take an app's key under this name."""
        return {**self.args, "key": MASK} if self.app["id"] == 0 and self.args.get("key") else self.args


def more_how(scope: Scope) -> str:
    """How this agent asks for the next part of an answer, with {} for the handle."""
    return 'more(handle="{}")' if scope.view.direct else 'call(more="{}")'


def say(text: str, error: bool = False) -> Result:
    return {"content": [{"type": "text", "text": text}], "isError": error}


class Gateway:
    def __init__(self, *, auth: Auth, apps: Apps, profiles: Profiles, approvals: Approvals, calls: Calls, upstream: Upstream,
                 control: PowerControl, health: Health, prefs: Prefs, vault: Vault, redactor: Redactor, tz: str,
                 clock: Callable[[], float] = time.time) -> None:
        self.auth, self.apps, self.profiles, self.approvals, self.calls = auth, apps, profiles, approvals, calls
        self.upstream, self.control, self.health, self.prefs = upstream, control, health, prefs
        self.vault, self.redactor, self.zone, self.clock = vault, redactor, ZoneInfo(tz), clock
        self.answers = Answers(clock)
        self.run_builtin: Callable[[str, Actor, dict[str, Any]], Any] | None = None     # manage.py: the management tools

    def scope(self, who: Caller) -> Scope:
        """What the key may reach at this moment. Asked again after every wait."""
        try:
            key = self.auth.key(who.key["id"])
        except PlugwayError:
            raise Refused("this key was revoked.") from None
        return Scope(self.profiles.view(key["profile_id"]), key["scope"] == "full", self.apps)

    # ---------------------------------------------------------------- calling a tool

    async def call(self, who: Caller, name: str, arguments: Any = None, reason: str = "") -> Result:
        try:
            scope = self.scope(who)
        except Refused as e:
            return say(NOT_DONE + e.text)
        tool = scope.resolve(str(name or ""))
        if isinstance(tool, Wrong):
            self._log_wrong(who, str(name or ""), tool, arguments)
            return say((NOT_DONE if tool.rule else FAILED) + tool.text, not tool.rule)
        app = BUILTIN_APP if tool.app_id == 0 else self.apps.rows[tool.app_id]
        run = Run(who, scope, app, tool, {}, str(reason or ""), self.clock())
        try:
            run.args = as_object(arguments)
            run.args = checked(tool.schema, run.args)
            answer = await (self._manage(run) if tool.app_id == 0 else self._pass_on(run))
        except BadArguments as e:
            self._log(run, "error", str(e))
            return say(f"{FAILED}{e}\n{tool.ref} takes: {json.dumps(tool.schema, ensure_ascii=False)[:6000]}", True)
        except Refused as e:
            self._log(run, e.status, e.text)
            return say(NOT_DONE + e.text)
        except Failed as e:
            text = self.redactor.scrub(str(e))
            self._log(run, "error", text)
            return say(FAILED + text, True)
        except asyncio.CancelledError:
            self._log(run, "error", "The agent stopped waiting.")
            raise
        except Exception:
            self._log(run, "error", "Plugway itself failed.")
            raise
        return self._trim(run, answer)

    async def _pass_on(self, run: Run) -> Result:
        self._there(run.app)
        if run.scope.view.policy(run.tool)[0] == "ask":
            await self._permission(run, "tool")
        elif self._sleeping(run.app) and run.scope.view.wake_rule(run.app) == "ask":
            await self._permission(run, "wake")
        self.control.call_started(run.app)
        try:
            await self._wake(run)
            self._recheck(run)
            return await self._send(run)
        finally:
            self.control.call_finished(run.app)

    def _sleeping(self, app: dict[str, Any]) -> bool:
        return self.control.state(app) == "asleep"

    def _there(self, app: dict[str, Any]) -> None:
        state = self.control.state(app)
        if state == "down" and self.control.may_use(app):
            since = datetime.fromtimestamp(app["state_since"], self.zone)
            now = datetime.fromtimestamp(self.clock(), self.zone)
            when = since.strftime("%H:%M" if since.date() == now.date() else "%-d %B, %H:%M")
            raise Failed(f"{app['name']} is down since {when}." + (f" {as_line(app['error'])}" if app["error"] else ""))
        if state == "off" or not self.control.may_use(app):
            raise Refused(f"{app['name']} is switched off. Only the user can switch it on.")
        if state == "disconnected":
            raise Refused(f"{app['name']} is hidden from agents. Only the user can switch it on again.")

    async def _wake(self, run: Run) -> None:
        if self.control.state(run.app) not in ("asleep", "waking"):
            return
        try:
            took = await self.control.wake(run.app)
        except WakeFailed as e:
            raise Failed(f"{e.detail} Nothing was run.") from None
        if took:
            run.notes.append(f"woke {run.app['name']} in {took:.1f} s")

    def _recheck(self, run: Run) -> None:
        """Waiting takes time, and rules, keys and tools may have changed meanwhile."""
        run.scope = self.scope(run.who)
        if run.app["id"] and not self.apps.find(run.app["id"]):
            raise Refused(f"{run.app['name']} was removed.")
        found = run.scope.resolve(run.tool.ref)
        if isinstance(found, Wrong):
            raise (Refused if found.rule else Failed)(found.text)
        yes = run.approval and run.approval["kind"] == "tool" and run.approval["profile_id"] == run.scope.view.id
        if run.scope.view.policy(found)[0] == "ask" and not yes:
            raise Refused(f"the user just changed the rule for {found.ref}: it asks first now. Make the same call again.")
        if run.app["id"]:
            self._there(run.app)

    async def _send(self, run: Run) -> Result:
        def sending() -> None:
            self._spend(run)
            run.begun = time.monotonic()

        limit = float(self.prefs["call_timeout_s"])
        try:
            answer = await self.upstream.call(run.app, run.who.key["id"], run.tool.name, run.args, limit, sending)
        except AppError as e:
            if isinstance(e, Unreachable):
                self.health.suspect(run.app)
            perhaps = e.reached and not isinstance(e, Answered) and run.tool.kind != "read"
            raise Failed(told(run.app, e.detail) + (" It may have happened all the same: check before you repeat it." if perhaps else "")) from None
        finally:
            run.took = time.monotonic() - run.begun if run.begun else 0.0
        try:
            self.apps.save(run.app["id"], quiet=True, last_call_at=self.clock())
        except sqlite3.Error:
            log.exception("The time of a call couldn't be saved")       # the call itself went well, and the agent must hear so
        return self._as_text(run, answer)

    # ---------------------------------------------------------------- permission

    def _mark(self, run: Run) -> str:
        return self.vault.mark([run.app["id"], run.tool.name, run.args])

    async def _permission(self, run: Run, kind: str, once_only: bool = False) -> None:
        """Returns once a person has allowed this, or raises Refused with what to tell the agent."""
        tool = run.tool.name if kind == "tool" else None
        row = await self.ask(run.who, run.scope, run.app, tool, run.shown if tool else {}, self._mark(run) if tool else "", run.reason,
                             self.prefs["ask_wait_s"] if kind == "tool" else 0, once_only)
        no = row["id"]
        what = f"{run.app['name']} {run.tool.name}" if kind == "tool" else f"waking {run.app['name']}"
        if row["status"] == "pending" and kind == "wake":
            raise Refused(f"{run.app['name']} is asleep. Access requested (#{no}); try again in a minute.", "waiting")
        if row["status"] == "pending":
            raise Refused(f"waiting for approval #{no} ({what}). Make the same call again after it's allowed.", "waiting")
        if row["status"] == "denied":
            raise Refused(f"the user said no to {what} (#{no}). Don't try it another way.")
        if row["status"] == "expired":
            raise Refused(f"nobody answered approval #{no} ({what}) in time.")
        if row["used"] and row["decision"] != "hour":
            raise Refused(f"approval #{no} was for one call, and that has run. Make the call again to ask for another.")
        run.approval = row
        run.notes.append(f"allowed (#{no})")

    async def ask(self, who: Caller, scope: Scope, app: dict[str, Any], tool: str | None, args: dict[str, Any], mark: str, reason: str,
                  wait: float, once_only: bool = False) -> dict[str, Any]:
        """The approval that covers this, asked for now if there is none, after waiting up to `wait` seconds for an answer."""
        kind = "tool" if tool else "wake"
        row = self.approvals.standing(kind, who.key["id"], scope.view.id, app["id"], tool, mark, once_only)
        if row is None:
            try:
                row = self.approvals.ask(kind=kind, app=app, tool=tool, args=args, mark=mark, reason=reason, agent=who.agent, key=who.key,
                                         profile=scope.view.row, once_only=once_only)
            except TooManyOpen:
                raise Refused("too many of your questions are waiting for the user already. Wait until some are answered.") from None
        return await self.approvals.wait(row["id"], wait) if row["status"] == "pending" else row

    def _spend(self, run: Run) -> None:
        if run.approval and not self.approvals.use(run.approval):
            raise Refused(f"approval #{run.approval['id']} was for one call, and that has run. Make the call again to ask for another.")

    # ---------------------------------------------------------------- Plugway's own tools

    async def _manage(self, run: Run) -> Result:
        assert self.run_builtin
        actor = run.who.actor
        if run.scope.view.policy(run.tool)[0] == "ask":
            await self._permission(run, "tool")
        for _ in range(2):
            fresh = run.approval and not run.approval["used"]
            exact = fresh and run.approval and run.approval["args_mark"] == self._mark(run)
            self._recheck(run)
            self._spend(run)
            run.begun = time.monotonic()
            try:
                text = await self.run_builtin(run.tool.name, actor.allowed() if exact else actor, run.args)
                return say(self.redactor.scrub(text))
            except NeedsPerson:
                if exact:
                    raise Refused("only the user can do this, in Plugway itself.") from None
                await self._permission(run, "tool", once_only=True)
            except Forbidden as e:
                raise Refused(e.detail) from None
            except PlugwayError as e:
                raise Failed(e.detail) from None
            finally:
                run.took = time.monotonic() - run.begun
        raise Refused("only the user can do this, in Plugway itself.")

    # ---------------------------------------------------------------- the answer

    def _as_text(self, run: Run, answer: Result) -> Result:
        """The app's content with its own key hidden, embedded text files as text, and structured data where there is no text."""
        content: list[dict[str, Any]] = []
        blocks = answer.get("content")
        for c in blocks if isinstance(blocks, list) else []:
            if not isinstance(c, dict):
                continue
            held = c.get("resource")
            if c.get("type") == "text":
                content.append({"type": "text", "text": self.redactor.own(run.app["id"], str(c.get("text") or ""))})
            elif c.get("type") == "resource" and isinstance(held, dict) and "text" in held:
                content.append({"type": "text", "text": self.redactor.own(run.app["id"], str(held["text"]))})
            else:
                content.append(self.redactor.own_in(run.app["id"], c))
        if answer.get("structuredContent") is not None and not any(c["type"] == "text" for c in content if "type" in c):
            text = json.dumps(answer["structuredContent"], ensure_ascii=False)
            content.insert(0, {"type": "text", "text": self.redactor.own(run.app["id"], text)})
        failed = bool(answer.get("isError"))
        if failed:
            first = next((c for c in content if c.get("type") == "text"), None)
            if first is None:
                content.insert(0, first := {"type": "text", "text": "The app gave no reason."})
            if not first["text"].startswith(FAILED):
                first["text"] = FAILED + first["text"]
        return {"content": content or [{"type": "text", "text": "(no output)"}], "isError": failed}

    def _trim(self, run: Run, answer: Result) -> Result:
        texts = [c["text"] for c in answer["content"] if c.get("type") == "text"]
        whole = "\n".join(texts)
        others = sum(len(str(c.get("data") or c.get("resource") or c.get("uri") or "")) for c in answer["content"] if c.get("type") != "text")
        self._log(run, "error" if answer["isError"] else "ok", whole[:500] if answer["isError"] else None, len(whole) + others)
        limit = self.prefs["answer_limit"]
        if len(whole) <= limit:
            return answer
        text = self.answers.first(run.who.key["id"], run.tool.app_id, run.tool.name, whole, limit, more_how(run.scope))
        rest = [c for c in answer["content"] if c.get("type") != "text"]
        return {"content": [{"type": "text", "text": text}, *rest], "isError": answer["isError"]}

    def more(self, who: Caller, handle: str) -> Result:
        found = self.answers.find(who.key["id"], str(handle or ""))
        if not found:
            return say(FAILED + "there is no such part. Parts are kept for 30 minutes; make the call again.", True)
        kept, n = found
        try:
            scope = self.scope(who)
        except Refused as e:
            return say(NOT_DONE + e.text)
        if kept.tool:           # a guide or description has no tool behind it
            tool = scope.view.policies.builtin.get(kept.tool) if kept.app_id == 0 else self.apps.tool(kept.app_id, kept.tool)
            if not tool or not scope.allowed(tool):
                return say(NOT_DONE + "this tool is no longer allowed for you.")
        return say(self.answers.part(kept, n, str(handle), more_how(scope)))

    # ---------------------------------------------------------------- the log

    def _log(self, run: Run, status: str, message: str | None, chars: int = 0) -> None:
        try:
            self.calls.add(at=run.at, agent=run.who.agent, key=run.who.key, app=run.app, tool=run.tool.name, args=run.shown,
                           ms=round(run.took * 1000), chars=chars, status=status, message=message, note="; ".join(run.notes) or None)
        except Exception:       # noqa: BLE001 - what happened has happened: a full disk must not turn it into another answer
            log.exception("A call couldn't be logged")

    def _log_wrong(self, who: Caller, name: str, wrong: Wrong, arguments: Any) -> None:
        """A refused call is worth a line when the tool exists; a typo isn't."""
        app = self.apps.find(name.partition(".")[0])
        tool = app and self.apps.tool(app["id"], name.partition(".")[2])
        if wrong.rule and app and tool:
            try:
                args = as_object(arguments)
            except BadArguments:
                args = {}
            self.calls.add(at=self.clock(), agent=who.agent, key=who.key, app=app, tool=tool.name, args=args, ms=0, status="refused", message=wrong.text)
