"""Fills the demo with two believable weeks: an account, ten apps, profiles, keys, calls, changes and two open questions."""

from __future__ import annotations

import random
import time
from typing import Any

from .actor import Actor
from .core import Core
from .demo_host import COMMANDS, SERVERS, Host, demo_key
from .gateway import Caller

EMAIL, PASSWORD = "demo@example.com", "demo-password-1"
DAY = 86400.0
INSTRUCTIONS = """I'm Mina. Keep answers short and use metric units.
Look things up instead of guessing: amounts in Ledger, dates in Trips.
Show me a message before you send it.
When you change something, say in one line what changed.
Never build or deploy on a Friday."""
ABOUT = {  # slug: colour, note, mode where Plugway can switch it, wake rule
    "recipes": ("#FF9DB0", "Theo doesn't eat mushrooms.", "on_demand", "auto"), "garden": ("#8BD450", "", "on_demand", "auto"),
    "ledger": ("#FFE14D", "Only read here unless I ask for a change.", "on_demand", "auto"), "trips": ("#9ADCF0", "", "always", "auto"),
    "library": ("#E3C08D", "", "off", "auto"), "photos": ("#B79CFF", "", "always", "auto"), "chores": ("#22C7B8", "", "always", "auto"),
    "weather": ("#4C8DFF", "", "always", "auto"), "postbox": ("#FFB02E", "Sign with Mina.", "always", "auto"),
    "workbench": ("#FF7A45", "Run the tests first.", "on_demand", "ask")}
PROFILES = [{"name": "Kitchen helper", "mode": "direct", "apps": ["recipes", "garden", "chores"]}, {"name": "Look, don't touch", "read_only": True}]
SETS = [{"name": "Dinner", "apps": ["recipes", "ledger", "chores"], "idle_minutes": 30}, {"name": "Workshop", "apps": ["workbench", "postbox"]}]
QUIET_MINUTES = 2                           # short, so that apps are seen falling asleep
KEYS = [("Claude Code", "Everyday", "claude-code 2.1"), ("Kitchen tablet", "Kitchen helper", "gemini-cli 0.9"),
        ("Morning summary", "Look, don't touch", "codex 1.4")]
# who (key), tool, arguments, weight, usual ms, usual characters
CALLS: list[tuple[int, str, dict[str, Any], int, int, int]] = [
    (0, "ledger.search_transactions", {"query": "groceries", "month": 11}, 8, 34, 900), (0, "ledger.get_month", {"month": 11}, 6, 28, 160),
    (0, "workbench.list_projects", {}, 6, 12, 150), (0, "workbench.run_tests", {"project": "birdhouse"}, 9, 1040, 18),
    (0, "workbench.build", {"project": "birdhouse"}, 4, 640, 40), (0, "postbox.search_mail", {"query": "library"}, 6, 22, 60),
    (0, "postbox.read_message", {"id": "m1"}, 5, 15, 90), (0, "trips.get_trip", {"trip": "Winter cabin"}, 4, 14, 60),
    (0, "photos.search_photos", {"query": "Lindau"}, 4, 19, 90), (0, "library.search_books", {"query": "Ines"}, 3, 11, 70),
    (1, "recipes.search_recipes", {"query": "quick"}, 9, 17, 140), (1, "recipes.get_recipe", {"name": "Chickpea curry"}, 7, 12, 130),
    (1, "recipes.shopping_list", {"recipes": ["Chickpea curry", "Plum cake"]}, 5, 16, 190), (1, "garden.what_to_water", {}, 6, 9, 110),
    (1, "garden.log_watering", {"bed": "South bed", "litres": 6}, 3, 10, 30), (1, "chores.mark_done", {"chore": "Bins out"}, 3, 8, 20),
    (2, "weather.forecast", {"place": "Lindau", "days": 2}, 14, 21, 60), (2, "chores.list_chores", {}, 14, 9, 180),
    (2, "postbox.list_unread", {}, 14, 13, 50), (2, "ledger.compare_months", {"first": 10, "second": 11}, 3, 26, 60)]
FAILS = [(0, "trips.train_times", {"start": "Lindau", "end": "Harbach", "day": "27 December"},
          "FAILED: Error executing tool train_times: The timetable service doesn't answer. Try again later."),
         (1, "recipes.get_recipe", {"name": "Plum tart"}, "FAILED: Error executing tool get_recipe: There is no recipe called Plum tart.")]


class Clock:
    """The real time, or a moment in the past while the demo's history is written."""

    def __init__(self) -> None:
        self.back = 0.0

    def __call__(self) -> float:
        return time.time() - self.back


async def seed(core: Core, host: Host, clock: Clock) -> list[tuple[str, dict[str, Any], str]]:
    """Returns the keys as (token, row, agent)."""
    user = core.auth.register(EMAIL, PASSWORD, "Mina")
    mina, claude = Actor("Mina", "web", person=True, user_id=user["id"]), Actor("Claude Code", "mcp")
    clock.back = 14 * DAY
    for i, slug in enumerate(SERVERS):
        clock.back = 14 * DAY - i * 400
        await _plug_in(core, host, slug, mina)
    clock.back = 13 * DAY
    core.manage.save_instructions(mina, INSTRUCTIONS)
    core.ops.apps.save(core.apps.get("photos")["id"], outside_use=1, outside_note="The picture frame in the hall")
    for fields in PROFILES:
        core.profiles.create(fields, mina)
    ids = {p["name"]: p["id"] for p in core.profiles.list()}
    keys = []
    for name, profile, agent in KEYS:
        token, row = core.auth.make_key(user["id"], name, "agent", ids[profile])
        core.db.update("keys", row["id"], {"last_agent": agent, "last_used_at": time.time() - 600 * row["id"]})
        core.activity.add(
            mina, f"Made the key {name} (agent).",
            kind="plugway.key.created", obj=f"key:{row['id']}", title=name,
        )
        keys.append((token, core.auth.key(row["id"]), agent))
    for fields in SETS:
        core.sets.create(fields, mina)
    everyday = ids["Everyday"]
    clock.back = 9 * DAY
    core.profiles.set_policies(everyday, [("postbox.send_mail", "ask"), ("postbox.reply", "ask")], mina)
    clock.back = 6 * DAY
    core.profiles.set_policies(everyday, [("workbench.deploy", "block")], mina)
    clock.back = 5 * DAY
    core.profiles.change(everyday, {"pins": ["postbox.search_mail"]}, mina)
    clock.back = 2 * DAY
    await core.ops.change("trips", {"note": "The cabin has no signal: save tickets offline."}, claude, "Changed the note about Trips.")
    await _calls(core, keys, time.time())
    for app in core.apps.all():
        if app["state"] == "asleep" and app["last_call_at"]:
            core.apps.save(app["id"], quiet=True, state_since=app["last_call_at"] + QUIET_MINUTES * 60)
    _questions(core, clock, keys, mina)
    clock.back = 2 * 3600.0
    _scanned(core, host)
    clock.back = 0
    return keys


async def _plug_in(core: Core, host: Host, slug: str, who: Actor) -> None:
    color, note, mode, rule = ABOUT[slug]
    where = ({"transport": "stdio", "command": host.python, "args": ["-m", "plugway.demo_host", slug]} if slug in COMMANDS
             else {"url": host.url(slug), "auth": "bearer", "key": demo_key(slug), "unit": f"compose:{slug}"})
    app = await core.ops.add({"name": SERVERS[slug].name, "slug": slug, "color": color, "note": note, "mode": "always", **where}, who)
    if rule == "ask" or mode == "on_demand":
        await core.ops.change(slug, {"wake_rule": rule, "idle_minutes": QUIET_MINUTES if mode == "on_demand" else 15}, who)
    if mode != "always" and core.control.can(app):
        await core.ops.change(slug, {"mode": mode}, who)
        await core.control.sleep(app)


def _scanned(core: Core, host: Host) -> None:
    """What `plugway scan` might have found on Mina's laptop."""
    blank = {"url": "", "command": "", "args": [], "env": {}, "auth": "none", "header_name": "", "key": "", "why": "", "disabled": False}
    key = demo_key("recipes")
    entries = {"claude-code": [{"name": "recipes", "transport": "http", "url": host.url("recipes"), "auth": "bearer", "key": key},
                               {"name": "star-map", "transport": "http", "url": "http://127.0.0.1:7415/mcp"},
                               {"name": "sheet-music", "transport": "sse", "url": "http://127.0.0.1:7420/sse"}],
               "codex": [{"name": "recipes", "transport": "http", "url": host.url("recipes"), "auth": "bearer", "key": key},
                         {"name": "postbox", "transport": "http", "url": host.url("postbox"), "auth": "bearer", "key": demo_key("postbox")}]}
    paths = {"claude-code": "~/.claude.json", "codex": "~/.codex/config.toml"}
    core.importer.report("mina-laptop", "macOS",
                         [{"agent": a, "path": paths[a], "entries": [{**blank, **e} for e in found]} for a, found in entries.items()])


async def _calls(core: Core, keys: list[tuple[str, dict[str, Any], str]], now: float) -> None:
    dice = random.Random(23)
    todo = []
    for day in range(14):
        busy = 14 if (day % 7) in (2, 3) else 30
        for _ in range(dice.randint(busy - 6, busy + 9)):
            todo.append(now - day * DAY - dice.uniform(0.02, 0.6) * DAY)
    costs = {row["id"]: core.agents.costs(core.profiles.view(row["profile_id"])) for _, row, _ in keys}
    with core.db.tx():
        for at in sorted(todo):
            failed = dice.random() < 0.035
            key, ref, args, message = dice.choice(FAILS) if failed else (*dice.choices(CALLS, [c[3] for c in CALLS])[0][:3], None)
            usual = next(((c[4], c[5]) for c in CALLS if c[1] == ref), (30, 90))
            _, row, agent = keys[key]
            slug, _, tool = ref.partition(".")
            app = core.apps.get(slug)
            woke = not failed and dice.random() < 0.05
            core.calls.add(at=at, agent=agent, key=row, app=app, tool=tool, args=args, ms=round(usual[0] * dice.uniform(0.7, 1.9)),
                           chars=round(usual[1] * dice.uniform(0.8, 1.3)), status="error" if failed else "ok", message=message,
                           note=f"woke {app['name']} in {dice.uniform(1.2, 2.4):.1f} s" if woke else None)
            core.apps.save(app["id"], quiet=True, last_call_at=at)
            if dice.random() < 0.2:
                core.db.insert("starts", {"at": at, "key_id": row["id"], "agent": agent, "through": costs[row["id"]]["total"],
                                          "direct": costs[row["id"]]["direct"]})


def _questions(core: Core, clock: Clock, keys: list[tuple[str, dict[str, Any], str]], mina: Actor) -> None:
    """Three that were answered and two that are waiting."""
    asked = [(26.0, "postbox.reply", {"id": "m2", "text": "Thank you, I'll bring it on Monday."}, "Answer the library", "once"),
             (20.0, "ledger.delete_transaction", {"id": 412}, "It looks like a double entry", "deny"),
             (3.5, "workbench.wipe_cache", {"project": "tide-clock"}, "The build uses old files", "hour"),
             (0.15, "postbox.send_mail", {"to": "Priya", "subject": "Friday", "text": "Hi Priya, Friday at seven works. Bring the dessert! Mina"},
              "You asked me to answer Priya about dinner", None),
             (0.03, "trips.cancel_trip", {"trip": "Weekend in Ghent"}, "The dates clash with the cabin", None)]
    _, row, agent = keys[0]
    for hours, ref, args, reason, answer in asked:
        clock.back = hours * 3600
        app, tool = core.apps.get(ref.partition(".")[0]), ref.partition(".")[2]
        profile = core.profiles.row(row["profile_id"])
        got = core.approvals.ask(kind="tool", app=app, tool=tool, args=args, mark=core.vault.mark([app["id"], tool, args]), reason=reason,
                                 agent=agent, key=row, profile=profile)
        if answer:
            clock.back -= 90
            core.approvals.decide(got["id"], answer, mina)


async def live_call(core: Core, keys: list[tuple[str, dict[str, Any], str]], dice: random.Random) -> None:
    """One made-up agent calls something, through the same door as a real one."""
    key, ref, args = dice.choices(CALLS, [c[3] for c in CALLS])[0][:3]
    _, row, agent = keys[key]
    await core.gateway.call(Caller(row, agent), ref, args, "")
