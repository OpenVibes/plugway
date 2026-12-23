"""Every decision about whether an app runs goes through one PowerControl.

This is the plain half: it starts and stops commands (stdio), and leaves HTTP apps alone because it has nothing to start
them with. power.py builds on it: HTTP servers, sleeping after quiet minutes, and what happens outside Plugway. What the
rest of Plugway relies on:

- `can(app)`, `info(app)`, `sleeps_at(app)`, `state(app)` answer at once.
- `wake(app)` returns once the app answers (seconds it took), or raises WakeFailed. Many callers share one wake-up, and a
  caller that goes away doesn't stop it for the others.
- `sleep(app)` stops it now; `apply(app)` makes it match its mode and `held` (after a change, and for every app at start).
- `may_use(app)`: whether agents may call it at all when it runs.
- `call_started` / `call_finished` surround every call, the wake-up included; `touch` is any other sign of use.
- An app's state is only ever changed with `apps.set_state`."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from .apps import Apps, told
from .prefs import Prefs
from .tasks import Tasks
from .upstream import Upstream
from .wire import AppError

log = logging.getLogger("plugway")


class WakeFailed(Exception):
    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


def _being_cancelled() -> bool:
    task = asyncio.current_task()
    return bool(task and task.cancelling())


class PowerControl:
    def __init__(self, apps: Apps, upstream: Upstream, prefs: Prefs) -> None:
        self.apps, self.upstream, self.prefs = apps, upstream, prefs
        self.tasks = Tasks()
        self.waking: dict[int, asyncio.Task[float]] = {}
        self.calls: dict[int, int] = {}                 # calls running right now, per app
        upstream.on_stdio_exit = self._process_ended

    # ---------------------------------------------------------------- questions

    def can(self, app: dict[str, Any]) -> bool:
        return app["transport"] == "stdio"

    def info(self, app: dict[str, Any]) -> dict[str, Any]:
        kind = "stdio" if app["transport"] == "stdio" else "helper" if app["unit"] else "none"
        return {"kind": kind, "unit": app["unit"] or None, "can": self.can(app)}

    def state(self, app: dict[str, Any]) -> str:
        return app["state"]

    def sleeps_at(self, app: dict[str, Any]) -> float | None:
        return None

    def may_use(self, app: dict[str, Any]) -> bool:
        """An app a person switched off stays closed to agents, even while its server runs for another reason."""
        return app["mode"] != "off" or self.should_run(app)

    async def helper_status(self) -> dict[str, Any]:
        return {"connected": False, "error": "The power helper isn't set up.", "units": 0}

    # ---------------------------------------------------------------- signs of use

    def touch(self, app: dict[str, Any]) -> None:
        pass

    def call_started(self, app: dict[str, Any]) -> None:
        self.calls[app["id"]] = self.calls.get(app["id"], 0) + 1
        self.touch(app)

    def call_finished(self, app: dict[str, Any]) -> None:
        left = self.calls.get(app["id"], 1) - 1
        if left > 0:
            self.calls[app["id"]] = left
        else:
            self.calls.pop(app["id"], None)
        self.touch(app)

    # ---------------------------------------------------------------- switching

    async def wake(self, app: dict[str, Any]) -> float:
        task = self.waking.get(app["id"])
        if task is None:
            if self.state(app) == "on":
                return 0.0
            task = self.waking[app["id"]] = self.tasks.spawn(self._wake(app))
            task.add_done_callback(lambda t: (self._woken(app["id"], t), t.cancelled() or t.exception()))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            if task.cancelled() and not _being_cancelled():
                raise WakeFailed(f"{app['name']} was switched off while it was waking.") from None
            raise

    def _woken(self, app_id: int, task: asyncio.Task[float]) -> None:
        if self.waking.get(app_id) is task:         # it may have been cancelled, and a newer one begun
            del self.waking[app_id]

    async def _wake(self, app: dict[str, Any]) -> float:
        if not self.can(app):
            raise WakeFailed(f"Plugway can't start {app['name']}. Link it to a power unit first.")
        started = time.monotonic()
        self.apps.set_state(app["id"], "waking")
        limit = float(self.prefs["wake_timeout_s"])
        try:
            async with asyncio.timeout(limit):
                await self.start_app(app)
                _, link = await self.upstream.session(app, None)
                self.apps.store_reading(app["id"], await self.upstream.read(app, link))
        except (AppError, TimeoutError) as e:
            why = told(app, e.detail) if isinstance(e, AppError) else (
                f"{app['name']} didn't answer within {limit:g} s of being started. Try again in a minute. "
                "If it always needs longer, the user can raise the waking time in Settings.")
            await self.wake_failed(app, why, e)
            raise WakeFailed(why) from None
        except Exception as e:      # noqa: BLE001 - whatever broke, the app must not stay `waking` for ever
            log.exception("Waking %s failed", app["slug"])
            why = f"{app['name']} couldn't be woken because Plugway itself failed. Its log says why."
            await self.wake_failed(app, why, e)
            raise WakeFailed(why) from None
        took = time.monotonic() - started
        ms = int(took * 1000)
        self.apps.save(app["id"], quiet=True, wake_ms=ms if app["wake_ms"] is None else (app["wake_ms"] * 2 + ms) // 3)
        self.apps.set_state(app["id"], "on")
        self.touch(app)
        return took

    async def start_app(self, app: dict[str, Any]) -> None:
        """Whatever must happen before the app can answer. A command starts by being connected to."""

    async def stop_app(self, app: dict[str, Any]) -> None:
        await self.upstream.close_app(app["id"])

    async def wake_failed(self, app: dict[str, Any], why: str, error: Exception) -> None:
        """Leaves nothing half started, so the next call begins from a clean state."""
        await self.stop_app(app)
        self.apps.set_state(app["id"], "down" if self.should_run(app) else self.rest_state(app), why)

    def should_run(self, app: dict[str, Any]) -> bool:
        """Whether its mode, or a person's hand, says it runs all the time."""
        return app["mode"] != "disconnected" and (app["mode"] == "always" or bool(app["held"]))

    def rest_state(self, app: dict[str, Any]) -> str:
        """The state of an app that isn't running."""
        return {"off": "off", "disconnected": "disconnected"}.get(app["mode"], "asleep")

    async def sleep(self, app: dict[str, Any]) -> None:
        self.stop_waking(app)
        await self.stop_app(app)
        self.apps.set_state(app["id"], self.rest_state(app))

    def stop_waking(self, app: dict[str, Any]) -> None:
        if task := self.waking.pop(app["id"], None):
            task.cancel()

    async def apply(self, app: dict[str, Any]) -> None:
        if app["mode"] == "disconnected":           # out of the agents' sight; the server itself may have other users
            self.stop_waking(app)
            await self.upstream.close_app(app["id"])
            self.apps.set_state(app["id"], "disconnected")
        elif not self.can(app):
            if app["state"] not in ("on", "down"):
                self.apps.set_state(app["id"], "on")
        elif self.should_run(app):
            if not self.upstream.running(app["id"]):
                self.apps.set_state(app["id"], "asleep")
                self.wake_soon(app)
        elif app["mode"] == "off" or not self.upstream.running(app["id"]):
            await self.sleep(app)

    def wake_soon(self, app: dict[str, Any]) -> None:
        async def quietly() -> None:
            try:
                await self.wake(app)
            except WakeFailed:
                pass                        # the app's state and error say so
        self.tasks.spawn(quietly())

    def _process_ended(self, app_id: int) -> None:
        app = self.apps.find(app_id)
        if app and app["state"] == "on":
            down = self.should_run(app)
            self.apps.set_state(app_id, "down" if down else self.rest_state(app), f"{app['name']}'s command ended." if down else None)

    # ---------------------------------------------------------------- life of the server

    async def start(self) -> None:
        for app in self.apps.all():
            await self.apply(app)

    async def loop(self) -> None:
        """Runs for as long as the server does, for whatever needs watching."""

    async def close(self) -> None:
        await self.tasks.close()
