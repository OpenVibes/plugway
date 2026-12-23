"""When apps run: waking HTTP servers through the power helper, sleep after quiet minutes, and noticing what happens
outside Plugway.

An app is marked asleep *before* its server is stopped, in one step with the last look at whether it's being used. So a
call that comes a moment later never runs into a stopping server: it waits for the stop and wakes the app again."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable

from .apps import Apps
from .control import PowerControl
from .helper import Helper, HelperGone
from .prefs import Prefs
from .upstream import Upstream
from .wire import Answered, AppError, Unreachable

TICK_S = 5.0                    # how often quiet apps are looked for
LOOK_S = 50.0                   # how often the helper is asked what really runs
KNOCK_S = 3.0
AGAIN_S = 60.0                  # until a server that couldn't be stopped is tried again
STOP_WAIT_S = 3.0               # how long a click on the switch waits for the server to end
START_LIST_S = 10.0             # Plugway's own start doesn't wait longer than this for the helper
RUNNING = ("running", "partial")
log = logging.getLogger("plugway")


class Power(PowerControl):
    def __init__(self, apps: Apps, upstream: Upstream, prefs: Prefs, socket: str = "off") -> None:
        super().__init__(apps, upstream, prefs)
        self.helper, self.clock = Helper(socket), apps.clock
        self.used: dict[int, float] = {}                    # app id → when it was last needed
        self.stopping: dict[int, asyncio.Task[None]] = {}
        self.owed: set[int] = set()                         # apps to put right when the helper is back
        self.retry_at: dict[int, float] = {}
        self.stale: set[int] = set()                        # apps whose `sleeps_at` moved since it was last told
        self.unit_every_s = 2.0                             # while waking: how often to look whether the server is still up
        # filled in by core.py
        self.kept: Callable[[int], bool] = lambda app_id: False                         # in a set that is on
        self.on_moved: list[Callable[[dict[str, Any], bool], None]] = []                # Plugway woke it / puts it to sleep
        self.on_noticed: Callable[[dict[str, Any], str], None] = lambda app, text: None  # something happened outside Plugway
        self.on_tick: list[Callable[[], None]] = []

    # ---------------------------------------------------------------- questions

    def linked(self, app: dict[str, Any]) -> bool:
        return app["transport"] == "http" and bool(app["unit"]) and self.helper.path is not None

    def can(self, app: dict[str, Any]) -> bool:
        return app["transport"] == "stdio" or self.linked(app)

    def should_run(self, app: dict[str, Any]) -> bool:
        return super().should_run(app) or (app["mode"] != "disconnected" and self.kept(app.get("id", 0)))

    def _busy(self, app: dict[str, Any]) -> bool:
        return app["id"] in self.waking or app["id"] in self.stopping

    def sleeps_at(self, app: dict[str, Any]) -> float | None:
        if app["state"] != "on" or app["mode"] != "on_demand" or not self.can(app) or self.should_run(app):
            return None
        if self.calls.get(app["id"]) or self._busy(app):
            return None
        return self.last_used(app) + app["idle_minutes"] * 60

    def last_used(self, app: dict[str, Any]) -> float:
        return self.used.get(app["id"], app["state_since"] or 0.0)

    async def helper_status(self) -> dict[str, Any]:
        try:
            units = await self.helper.units(limit=5.0)
        except AppError as e:
            return {"connected": False, "error": e.why if isinstance(e, HelperGone) else e.detail, "units": 0}
        return {"connected": True, "error": None, "units": len(units)}

    # ---------------------------------------------------------------- use and quiet

    def touch(self, app: dict[str, Any]) -> None:
        self.used[app["id"]] = self.clock()
        self.stale.add(app["id"])

    def tick(self) -> None:
        """Puts to sleep what has been quiet for long enough. There is no waiting between the look and the decision."""
        now = self.clock()
        for app in self.apps.connected():
            if self.last_used(app) > now:       # the clock was set back: count its quiet minutes from here
                self.touch(app)
            due = self.sleeps_at(app)
            if due is not None and due <= now and self.retry_at.get(app["id"], 0.0) <= now:
                self.rest(app)
        stale, self.stale = self.stale, set()
        for app_id in stale:
            if app := self.apps.find(app_id):
                self.apps.publish(app)
        for f in self.on_tick:
            f()

    async def loop(self) -> None:
        looked = time.monotonic()
        while True:
            await asyncio.sleep(TICK_S)
            try:
                self.tick()
                if time.monotonic() - looked >= LOOK_S:
                    looked = time.monotonic()
                    await self.look()
            except Exception:           # noqa: BLE001 - one bad round must not end the watch
                log.exception("Watching the apps failed")

    # ---------------------------------------------------------------- waking

    async def _wake(self, app: dict[str, Any]) -> float:
        took = await super()._wake(app)
        self._moved(app, True)
        return took

    async def start_app(self, app: dict[str, Any]) -> None:
        if ending := self.stopping.get(app["id"]):
            await asyncio.wait({ending})
        if not self.linked(app):
            return
        self.apps.save(app["id"], quiet=True, stopped_by_us=0)
        try:
            await self.helper.start(app["unit"])
        except AppError as e:
            e.detail = f"It couldn't be started: {e.detail}"
            raise
        self.owed.discard(app["id"])
        await self._until_it_answers(app)

    async def _until_it_answers(self, app: dict[str, Any]) -> None:
        """A server that is starting refuses, resets or answers 5xx for a while. A clear no, such as a wrong key, ends the wait."""
        pause, looked, gone = 0.1, time.monotonic(), 0
        while True:
            try:
                await self.upstream.session(app, None)
                return
            except AppError as e:
                if isinstance(e, Answered) or not (e.reached or isinstance(e, Unreachable)):
                    raise
            if time.monotonic() - looked >= self.unit_every_s:
                looked = time.monotonic()
                try:
                    gone = gone + 1 if await self.helper.status(app["unit"]) == "stopped" else 0
                except AppError:
                    pass                # the server may well be coming up; the time limit decides
                if gone >= 2:
                    raise AppError("It stopped again right after it was started. Its own log on the server says why.")
            await asyncio.sleep(pause)
            pause = min(1.0, pause * 1.5)

    async def wake_failed(self, app: dict[str, Any], why: str, error: Exception) -> None:
        if not self.linked(app):
            await super().wake_failed(app, why, error)
        elif self.should_run(app):
            # left running if it runs: a slow start still gets there, and the health check notices
            await self.upstream.close_app(app["id"])
            self.apps.set_state(app["id"], "down", why)
            if isinstance(error, HelperGone):
                self.owed.add(app["id"])
        elif isinstance(error, HelperGone):
            self.apps.set_state(app["id"], self.rest_state(app), why)
        else:
            self.rest(app, why)

    # ---------------------------------------------------------------- stopping

    def rest(self, app: dict[str, Any], failed: str | None = None) -> asyncio.Task[None]:
        """Marks the app asleep (or off) at once and stops it in the background. `failed`: why it couldn't be woken."""
        self.stop_waking(app)
        self.apps.set_state(app["id"], self.rest_state(app), failed)
        task = self.stopping.get(app["id"])
        if task is None:
            task = self.stopping[app["id"]] = self.tasks.spawn(self._stop(app, bool(failed)))
            task.add_done_callback(lambda _: self.stopping.pop(app["id"], None))
        return task

    async def sleep(self, app: dict[str, Any]) -> None:
        await asyncio.wait({self.rest(app)}, timeout=STOP_WAIT_S)

    def let_go(self, app: dict[str, Any]) -> None:
        """A set has stopped keeping it awake: back to its own mode, with its quiet minutes counted from the last call."""
        if self.should_run(app) or not self.can(app) or app["mode"] == "disconnected":
            return
        if app["mode"] == "off" or app["state"] in ("waking", "down"):
            self.rest(app)
        else:
            self.used[app["id"]] = app["last_call_at"] or 0.0
            due = self.sleeps_at(app)
            if due is not None and due <= self.clock():
                self.rest(app)

    async def _stop(self, app: dict[str, Any], failed: bool) -> None:
        self._moved(app, False)
        await self.stop_app(app)
        if not self.linked(app):
            return
        self.apps.save(app["id"], quiet=True, stopped_by_us=1)
        try:
            await self.helper.stop(app["unit"])
        except AppError as e:
            self.owed.add(app["id"])
            self.retry_at[app["id"]] = self.clock() + AGAIN_S
            if not failed and app["state"] in ("asleep", "off"):    # it still runs, and nobody has begun to wake it
                self._moved(app, True)
                self.apps.set_state(app["id"], "on", f"{app['name']} couldn't be stopped: {e.detail}")
        else:
            self.owed.discard(app["id"])

    def _moved(self, app: dict[str, Any], awake: bool) -> None:
        for f in self.on_moved:
            f(app, awake)

    # ---------------------------------------------------------------- modes

    async def apply(self, app: dict[str, Any]) -> None:
        if app["mode"] == "off" and not app["held"]:
            await self.sleep(app)               # a person just said so, which counts for more than a set that is on
        elif not self.linked(app) or app["mode"] == "disconnected":
            await super().apply(app)
        elif self.should_run(app):
            if app["state"] != "on":
                self.wake_soon(app)
        else:
            await self._as_it_is(app)

    async def _as_it_is(self, app: dict[str, Any]) -> None:
        """On demand: whatever runs may run until it's quiet, whatever doesn't is asleep."""
        if app["state"] == "on" or await self._answers(app):
            if not self._busy(app):
                self.touch(app)
                self.apps.set_state(app["id"], "on", app["error"] if app["state"] == "on" else None)
        elif not self._busy(app):
            self.apps.set_state(app["id"], self.rest_state(app))

    async def _answers(self, app: dict[str, Any]) -> bool:
        try:
            async with asyncio.timeout(KNOCK_S):
                link = await self.upstream.open(app, KNOCK_S)
        except (AppError, TimeoutError):
            return False
        self.tasks.spawn(link.close())
        return True

    async def start(self) -> None:
        """Every app's mode again. A wake-up Plugway was in the middle of when it ended is forgotten first."""
        linked = [a for a in self.apps.all() if self.linked(a) and a["mode"] != "disconnected"]
        for app in self.apps.all():
            if app["state"] == "waking":
                self.apps.set_state(app["id"], self.rest_state(app))
            if app not in linked:
                await self.apply(app)
        if not linked:
            return
        try:
            units = {u["id"]: str(u.get("state")) for u in await self.helper.units(START_LIST_S)}
        except AppError:
            self.owed |= {a["id"] for a in linked}
            return
        await asyncio.gather(*(self._put_right(a, units.get(a["unit"], "unknown")) for a in linked))

    async def _put_right(self, app: dict[str, Any], unit: str) -> None:
        """An app after a time without control over it: at Plugway's start, or once the helper is back."""
        self.owed.discard(app["id"])
        if self.should_run(app):
            if unit == "stopped" and app["state"] == "on":
                self.apps.set_state(app["id"], self.rest_state(app))
            if app["state"] != "on":
                self.wake_soon(app)
        elif unit in RUNNING and app["stopped_by_us"]:
            self.rest(app)                              # it came back without being asked, or never got the message
        elif unit == "stopped":
            self.apps.set_state(app["id"], self.rest_state(app))
        else:
            await self._as_it_is(app)

    # ---------------------------------------------------------------- what happens outside Plugway

    async def look(self) -> None:
        """Compares what the helper sees with what Plugway believes. Anything that moved meanwhile is left for the next look."""
        apps = {a["id"]: (a, _mark(a)) for a in self.apps.connected() if self.linked(a) and not self._busy(a)}
        if not apps:
            return
        try:
            units = {u["id"]: str(u.get("state")) for u in await self.helper.units()}
        except AppError:
            return

        def still(app: dict[str, Any], mark: tuple[Any, ...]) -> bool:
            return self.apps.find(app["id"]) is app and not self._busy(app) and _mark(app) == mark

        async def compare(app: dict[str, Any], mark: tuple[Any, ...]) -> None:
            unit = units.get(app["unit"], "unknown")
            if not still(app, mark):
                return
            if app["id"] in self.owed:
                await self._put_right(app, unit)
            elif unit in RUNNING and app["state"] in ("asleep", "off"):
                if await self._answers(app) and still(app, mark):
                    self._started_outside(app)
            elif unit == "stopped" and app["state"] in ("on", "down"):
                # a wrong unit can say stopped about a server that is fine; the server itself has the last word
                if not self.calls.get(app["id"]) and not await self._answers(app) and still(app, mark):
                    self._stopped_outside(app)
            elif app["state"] == "on" and app["error"]:
                self.apps.set_state(app["id"], "on")

        for r in await asyncio.gather(*(compare(a, mark) for a, mark in apps.values()), return_exceptions=True):
            if isinstance(r, Exception):
                log.error("Looking at an app failed", exc_info=r)

    def _started_outside(self, app: dict[str, Any]) -> None:
        self.apps.save(app["id"], quiet=True, stopped_by_us=0)
        self.touch(app)
        self.apps.set_state(app["id"], "on")
        self._moved(app, True)
        self.on_noticed(app, f"{app['name']} was started outside Plugway.")

    def _stopped_outside(self, app: dict[str, Any]) -> None:
        text = f"{app['name']} was stopped outside Plugway."
        was_on = app["state"] == "on"
        self.tasks.spawn(self.upstream.close_app(app["id"]))
        if app["mode"] == "always":
            if was_on:
                self.apps.set_state(app["id"], "down", text)
        else:
            self.apps.save(app["id"], quiet=True, held=0)
            self.apps.set_state(app["id"], self.rest_state(app))
        if was_on:
            self.on_noticed(app, text)


def _mark(app: dict[str, Any]) -> tuple[Any, ...]:
    return app["state"], app["state_since"], app["mode"], app["held"], app["unit"]
