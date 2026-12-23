"""The two optional links to other apps.

Ping Mail: each new approval is also sent as a question with the answers Allow and Deny. The answer counts as the person's.
WebYard: while Plugway keeps an app asleep, the site at the same host and port is paused there, so nobody is told that it's
down. Only sites Plugway itself paused are switched live again."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Iterable

import httpx

from .actor import Actor
from .addresses import host_of, place, server_names
from .approvals import Approvals
from .apps import Apps
from .bus import Bus
from .db import DB, PlugwayError, iso, jload
from .foreign import in_plain_sight
from .prefs import Prefs
from .tasks import Tasks

HOLD_S = 50                     # how long Ping Mail may hold a request for an answer
AGAIN_S = 60.0
YES, NO = {"allow", "yes", "ok"}, {"deny", "no"}
PAUSED = "webyard_paused"       # setting: app id → the sites Plugway paused for it
TITLES = {"pingmail": "Ping Mail", "webyard": "WebYard"}
log = logging.getLogger("plugway")


class LinkFailed(Exception):
    pass


class Links:
    def __init__(self, db: DB, bus: Bus, prefs: Prefs, approvals: Approvals, apps: Apps, can: Callable[[dict[str, Any]], bool],
                 http: httpx.AsyncClient, public_url: str, names: Iterable[str], clock: Callable[[], float] = time.time) -> None:
        self.db, self.bus, self.prefs, self.approvals, self.apps, self.can = db, bus, prefs, approvals, apps, can
        self.http, self.public_url, self.names, self.clock = http, public_url, tuple(names), clock
        self.tasks = Tasks()
        self.pauses: tuple[float, ...] = (5, 30, 120)               # between tries to send a question
        self.following: dict[int, asyncio.Task[None]] = {}          # approval → the task that waits for its answer
        self.wanted: dict[int, bool] = {}                           # app id → whether its site should be live
        self.next_try = 0.0
        self._yard = asyncio.Lock()
        approvals.on_created.append(self._created)
        approvals.on_decided.append(self._decided)

    async def start(self) -> None:
        for row in self.db.q("SELECT id FROM approvals WHERE status='pending' AND mail_id IS NOT NULL"):
            self._follow(row["id"])

    async def close(self) -> None:
        await self.tasks.close()

    # ---------------------------------------------------------------- asking the other app

    async def _ask(self, name: str, method: str, path: str, body: Any = None, timeout: float = 15.0) -> dict[str, Any]:
        link, title = self.prefs.link(name), TITLES[name]
        try:
            r = await self.http.request(method, f"{link['url']}/api/v1{path}", json=body, timeout=timeout,
                                        headers={"Authorization": f"Bearer {link['key']}"} if link["key"] else {})
            got = r.json() if r.content else {}
        except (httpx.HTTPError, httpx.InvalidURL):
            raise LinkFailed(f"{title} doesn't answer at {link['url']}.") from None
        except ValueError:
            raise LinkFailed(f"What answers at {link['url']} isn't {title}.") from None
        if r.status_code == 401:
            raise LinkFailed(f"{title} refused the key.")
        if r.status_code == 403:
            raise LinkFailed(f"This key isn't allowed to do that in {title}. Use a {'send' if name == 'pingmail' else 'full'} key.")
        if r.status_code >= 300 or not isinstance(got, dict):
            raise LinkFailed(f"{title} answered with the error {r.status_code}.")
        return got

    def _said(self, name: str, error: str | None) -> None:
        """Shows how the last try went in Settings, if that is news."""
        if self.prefs.link(name)["error"] != error:
            self.prefs.set_link(name, error=error)
            self.bus.publish("settings")

    async def test(self, name: str) -> dict[str, Any]:
        link = self.prefs.link(name)
        if not link["url"] or not link["key"]:
            return {"ok": False, "detail": "Save an address and a key first."}
        try:
            health = await self._ask(name, "GET", "/health")
            if health.get("app") != {"pingmail": "smartmail", "webyard": "webyard"}[name]:
                raise LinkFailed(f"What answers at {link['url']} isn't {TITLES[name]}.")
            detail = await (self._test_mail() if name == "pingmail" else self._test_yard())
        except LinkFailed as e:
            self._said(name, str(e))
            return {"ok": False, "detail": str(e)}
        self._said(name, None)
        return {"ok": True, "detail": detail}

    # ---------------------------------------------------------------- Ping Mail

    async def _test_mail(self) -> str:
        await self._ask("pingmail", "POST", "/mails", {
            "subject": "Plugway is linked", "body": "Approvals will arrive here as questions.", "priority": "low", "sender": "Plugway",
            "kind": "app", "dedupe": "plugway-test"})
        return "Works. A test mail is in your inbox."

    def _created(self, row: dict[str, Any]) -> None:
        if self.prefs.link("pingmail")["on"]:
            self._follow(row["id"])

    def _decided(self, row: dict[str, Any]) -> None:
        task = self.following.pop(row["id"], None)
        if task and task is not asyncio.current_task():
            task.cancel()

    def _follow(self, approval_id: int) -> None:
        task = self.following[approval_id] = self.tasks.spawn(self._question(approval_id))
        task.add_done_callback(lambda _: self.following.pop(approval_id, None))

    def _open(self, approval_id: int) -> dict[str, Any] | None:
        """The approval while it still needs an answer by mail."""
        self.approvals.expire()
        row = self.db.one("SELECT * FROM approvals WHERE id=? AND status='pending'", (approval_id,))
        return row if self.prefs.link("pingmail")["on"] else None

    async def _question(self, approval_id: int) -> None:
        after = tries = 0
        while row := self._open(approval_id):
            try:
                if row["mail_id"] is None:
                    sent = await self._ask("pingmail", "POST", "/mails", self._mail(row))
                    self.db.update("approvals", approval_id, {"mail_id": int(sent["mail"]["id"])})
                    self._said("pingmail", None)
                else:
                    got = await self._ask("pingmail", "GET", f"/mails/{row['mail_id']}/replies?wait={HOLD_S}&after={after}", timeout=HOLD_S + 20)
                    for reply in got.get("replies") or []:
                        after = max(after, int(reply["id"]))
                        if self._answer(approval_id, reply):
                            return
                    if not got.get("replies"):
                        await asyncio.sleep(0.2)        # a server that doesn't hold the request must not be asked in a tight loop
                tries = 0
            except (LinkFailed, KeyError, TypeError, ValueError) as e:
                self._said("pingmail", str(e) if isinstance(e, LinkFailed) else "Ping Mail said something Plugway doesn't understand.")
                await asyncio.sleep(self.pauses[min(tries, len(self.pauses) - 1)])
                tries += 1

    def _answer(self, approval_id: int, reply: dict[str, Any]) -> bool:
        word = str(reply.get("choice") or reply.get("body") or "").strip().lower().rstrip(".!")
        if word not in YES | NO:
            return False
        try:
            self.approvals.decide(approval_id, "once" if word in YES else "deny", Actor("Ping Mail", "mail", person=True))
        except PlugwayError as e:
            log.info("An answer by mail came too late: %s", e.detail)
        return True

    def _mail(self, row: dict[str, Any]) -> dict[str, Any]:
        """Everything the agent wrote stands indented or in quotes on one line, so it can't pose as Plugway's own words."""
        out = self.approvals.out(row)
        app, who = row["app_name"], row["key_name"] or row["agent"] or "An agent"
        what = f"use {app}: {row['tool']}" if row["kind"] == "tool" else f"wake {app}"
        lines = [f"{who} wants to {what}."]
        if row["reason"]:
            lines.append("Its reason: \"" + " ".join(row["reason"].split()).replace('"', "'") + "\"")
        if row["kind"] == "tool" and out["args"] != "{}":
            args = in_plain_sight(jload(row["args"], {}), 4000)
            lines.append("With:\n\n" + "\n".join(f"    {line}" for line in args.splitlines()))
        lines.append(f"Allow counts for this one call. The question closes at {iso(row['expires_at'])}." if row["kind"] == "tool"
                     else f"The question closes at {iso(row['expires_at'])}.")
        return {"subject": f"{who} wants to {what}"[:200], "body": "\n\n".join(lines), "priority": "high", "sender": "Plugway", "kind": "app",
                "needs_reply": True, "choices": ["Allow", "Deny"], "dedupe": f"plugway-approval-{row['id']}-{int(row['created_at'])}",
                "source": {"app": "plugway", "ref": f"approval-{row['id']}"},
                "links": [{"label": "Open in Plugway", "url": f"{self.public_url}/app/#/approvals"}] if self.public_url else []}

    # ---------------------------------------------------------------- WebYard

    def moved(self, app: dict[str, Any], awake: bool) -> None:
        """Plugway woke an app, or is putting it to sleep."""
        if app["transport"] == "http" and self._yard_ready() and (self.prefs.link("webyard")["on"] or awake):
            self.wanted[app["id"]] = awake
            self.tasks.spawn(self._sync())

    def _yard_ready(self) -> bool:
        link = self.prefs.link("webyard")
        return bool(link["url"] and link["key"])

    def changed(self) -> None:
        """The link was changed in Settings: pause what sleeps already, or let go of everything when it was switched off."""
        if not self._yard_ready():
            return
        if self.prefs.link("webyard")["on"]:
            self.wanted |= {a["id"]: False for a in self.apps.connected()
                            if a["transport"] == "http" and self.can(a) and a["state"] in ("asleep", "off")}
        else:
            self.wanted = {int(i): True for i in self.prefs.get(PAUSED, {})}
        self.tasks.spawn(self._sync())

    def tick(self) -> None:
        """Tries again what failed, and lets go of sites whose app was unplugged."""
        gone = [int(i) for i in self.prefs.get(PAUSED, {}) if not self.apps.find(int(i))]
        self.wanted |= dict.fromkeys(gone, True)
        if self.wanted and self.clock() >= self.next_try and self._yard_ready() and not self._yard.locked():
            self.tasks.spawn(self._sync())

    async def _sync(self) -> None:
        async with self._yard:
            while self.wanted:
                app_id, live = next(iter(self.wanted.items()))
                try:
                    await (self._live(app_id) if live else self._pause(app_id))
                except (LinkFailed, KeyError, TypeError) as e:
                    self._said("webyard", str(e) if isinstance(e, LinkFailed) else "WebYard said something Plugway doesn't understand.")
                    self.next_try = self.clock() + AGAIN_S
                    return
                if self.wanted.get(app_id) is live:         # else it moved again meanwhile
                    del self.wanted[app_id]
                self._said("webyard", None)

    async def _sites(self) -> list[dict[str, Any]]:
        return (await self._ask("webyard", "GET", "/sites"))["sites"]

    def _matching(self, app: dict[str, Any], sites: list[dict[str, Any]]) -> list[dict[str, Any]]:
        here = server_names(*self.names, host_of(self.prefs.link("webyard")["url"]))
        mine = place(app["url"], here)

        def there(site: dict[str, Any]) -> set[Any]:
            target = str((site.get("check") or {}).get("target") or "")
            urls = [str(site.get("url") or ""), target if "://" in target else f"http://{target}"]
            return {p[:2] for u in urls if (p := place(u, here))}
        return [s for s in sites if mine and mine[:2] in there(s)]

    async def _pause(self, app_id: int) -> None:
        app = self.apps.find(app_id)
        if not app:
            return
        for site in self._matching(app, await self._sites()):
            if not site.get("paused"):                      # one a person paused stays theirs
                await self._ask("webyard", "PATCH", f"/sites/{site['id']}", {"paused": True})
                paused = dict(self.prefs.get(PAUSED, {}))
                paused[str(app_id)] = sorted({*paused.get(str(app_id), []), site["id"]})
                self.prefs.set(PAUSED, paused)

    async def _live(self, app_id: int) -> None:
        mine = self.prefs.get(PAUSED, {}).get(str(app_id))
        if not mine:
            return
        there = {s["id"] for s in await self._sites() if s.get("paused")}
        for site_id in mine:
            if site_id in there:
                await self._ask("webyard", "PATCH", f"/sites/{site_id}", {"paused": False})
        self.prefs.set(PAUSED, {k: v for k, v in self.prefs.get(PAUSED, {}).items() if k != str(app_id)})

    async def _test_yard(self) -> str:
        sites = await self._sites()
        n = sum(bool(self._matching(a, sites)) for a in self.apps.all() if a["transport"] == "http")
        return f"Works. WebYard watches {len(sites)} site{'s' * (len(sites) != 1)}, and {n} of your apps {'is' if n == 1 else 'are'} among them."
