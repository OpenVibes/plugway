"""All the parts of a running Plugway, put together once. Routes and /mcp get everything they need from here."""

from __future__ import annotations

import asyncio
import logging
import time
from functools import partial
from typing import Any, Callable

from .activity import Activity
from .actor import Actor
from .addresses import host_of
from .agents import Agents
from .apps import Apps
from .approvals import Approvals
from .auth import Auth
from .bus import Bus
from .calls import Calls
from .catalog import Catalog
from .changes import Changes
from .config import Settings
from .db import DB, NotFound
from .feed import Feed
from .gateway import Gateway
from .health import Health
from .importer import Importer
from .links import Links
from .manage import Manage
from .mcp_server import McpServer
from .ops import Ops
from .policies import Policies
from .power import Power
from .prefs import Prefs
from .profiles import Profiles
from .search import Search
from .secret import Redactor, Vault
from .sets import PLUGWAY, Sets
from .stdio import make_tray
from .tasks import Tasks
from .upstream import Upstream
from .welcome import Welcome

log = logging.getLogger("plugway")
DB_NAME = "plugway.sqlite"
SWEEP_S = 60.0
ControlMaker = Callable[[Apps, Upstream, Prefs], Power]


class Core:
    def __init__(self, settings: Settings, control: ControlMaker | None = None, clock: Callable[[], float] = time.time,
                 http: Any = None) -> None:
        settings.data.mkdir(parents=True, exist_ok=True)
        self.settings, self.clock = settings, clock
        self.db = DB(settings.data / DB_NAME)
        self.bus, self.tasks = Bus(), Tasks()
        self.vault, self.redactor = Vault(settings.data), Redactor()
        self.prefs = Prefs(self.db, settings, self.vault)
        self.auth = Auth(self.db, settings.registration, clock)
        self.tray = make_tray(settings.tray)
        self.upstream = Upstream(self.vault, self.tray, clock, http)
        self.apps = Apps(self.db, self.bus, self.vault, self.redactor, clock)
        self.control = (control or partial(Power, socket=settings.power))(self.apps, self.upstream, self.prefs)
        self.health = Health(self.apps, self.upstream, self.control)
        self.activity = Activity(self.db, self.bus, clock, settings.tz)
        self.feed = Feed(self.db, clock)
        self.changes = Changes(self.db, self.redactor, settings.tz, clock)
        self.policies = Policies(self.db)
        self.profiles = Profiles(self.db, self.bus, self.apps, self.policies, self.activity, clock)
        self.approvals = Approvals(self.db, self.bus, self.feed, self.vault, self.redactor, clock)
        self.calls = Calls(self.db, self.bus, self.redactor, clock, settings.tz)
        self.welcome = Welcome(self.prefs, clock)
        names = (host_of(settings.public_url), settings.app_host)
        self.ops = Ops(self.apps, self.upstream, self.control, self.activity, self.approvals, self.profiles, self.vault, names, clock)
        self.manage = Manage(self.apps, self.ops, self.profiles, self.activity, self.calls, self.welcome, self.bus, settings.tz, self.changes)
        self.search = Search(self.apps, self.policies.builtin.values)
        self.gateway = Gateway(auth=self.auth, apps=self.apps, profiles=self.profiles, approvals=self.approvals, calls=self.calls,
                               upstream=self.upstream, control=self.control, health=self.health, prefs=self.prefs, vault=self.vault,
                               redactor=self.redactor, tz=settings.tz, clock=clock)
        self.agents = Agents(self.apps, self.gateway, self.search, self.welcome)
        self.mcp = McpServer(self.auth, self.db, self.agents, clock)
        self.catalog = Catalog(settings.app_host)
        self.sets = Sets(self.db, self.bus, self.apps, self.control, self.ops, self.profiles, self.activity, self.manage, clock)
        own = [f"http://127.0.0.1:{settings.port}/mcp", *([f"{settings.public_url}/mcp"] if settings.public_url else [])]
        self.importer = Importer(self.db, self.bus, self.apps, self.ops, self.vault, self.redactor, names, own, clock)
        self.links = Links(self.db, self.bus, self.prefs, self.approvals, self.apps, self.control.can, self.upstream.http,
                           settings.public_url, names, clock)
        self._connect_parts()

    def _connect_parts(self) -> None:
        self.apps.counts, self.apps.power, self.apps.sleeps_at = self.calls.day_counts, self.control.info, self.control.sleeps_at
        self.apps.on_trouble = self.feed.trouble
        self.profiles.costs = self.agents.costs
        self.gateway.run_builtin = self.manage.run
        self.approvals.on_always = self._always
        self.approvals.on_decided.append(self._decided)
        self.control.on_moved.append(self.links.moved)
        self.control.on_tick.append(self.links.tick)
        self.control.on_noticed = lambda app, text: self.activity.add(
            PLUGWAY, text, app["slug"],
            kind="plugway.app.started" if text.endswith(" was started outside Plugway.") else "plugway.app.stopped",
            obj=f"app:{app['id']}", title=app["name"],
        )

    def _always(self, row: dict[str, Any], by: Actor) -> None:
        """"Always" becomes the profile's own rule, so it is seen and can be changed like any other."""
        if row["kind"] == "tool":
            ref = f"{row['app_slug']}.{row['tool']}"
            self.profiles.set_policies(row["profile_id"], [(ref, "allow")], by, f"{ref} is always allowed in {row['profile_name']}.")
            return
        app = self.apps.find(row["app_id"])
        if not app:
            raise NotFound("The app was removed meanwhile.")
        profile = self.profiles.row(row["profile_id"])
        wake = {**self.profiles.out(profile)["wake"], app["slug"]: "auto"}
        self.profiles.change(profile["id"], {"wake": wake}, by, f"{app['name']} wakes by itself in {profile['name']}.")

    def _decided(self, row: dict[str, Any]) -> None:
        app = self.apps.find(row["app_id"])
        if row["kind"] == "wake" and row["status"] == "allowed" and app and self.control.state(app) == "asleep":
            self.approvals.use(row)
            self.control.wake_soon(app)

    async def revoke_key(self, key_id: int, who: Actor) -> None:
        with self.db.tx():
            key = self.auth.revoke_key(key_id)
            self.approvals.expire("key_id=?", key_id)
            self.activity.add(
                who, f"Revoked the key {key['name']}.",
                kind="plugway.key.deleted", obj=f"key:{key['id']}", title=key["name"],
            )
        self.mcp.drop_key(key_id)
        await self.upstream.close_key(key_id)

    # ---------------------------------------------------------------- running

    async def start(self) -> None:
        self.bus.bind(asyncio.get_running_loop())
        await self.control.start()
        await self.links.start()
        if self.settings.background:
            self.tasks.spawn(self.health.loop())
            self.tasks.spawn(self.control.loop())
            self.tasks.spawn(self._sweep())

    async def _sweep(self) -> None:
        cleaned = 0.0
        while True:
            try:
                self.approvals.expire()
                await self.upstream.close_quiet()
                if time.monotonic() - cleaned > 3600 or not cleaned:
                    cleaned = time.monotonic()
                    self.clean_up()
            except Exception:       # noqa: BLE001 - keep sweeping whatever one round hit
                log.exception("Clean-up failed")
            await asyncio.sleep(SWEEP_S)

    def clean_up(self) -> None:
        days = self.prefs["log_days"]
        self.calls.prune(days)
        self.approvals.prune(days)
        self.feed.prune()
        self.ops.empty_old()
        self.importer.forget_old()

    async def close(self) -> None:
        self.bus.close()
        await self.tasks.close()
        await self.links.close()
        await self.health.close()
        await self.control.close()
        await self.upstream.close()
        self.auth.close()


