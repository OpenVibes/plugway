"""Plain words → the right tool, tried on the demo's ten apps."""

from __future__ import annotations

from pathlib import Path

from plugway.apps import Apps
from plugway.bus import Bus
from plugway.db import DB
from plugway.demo_host import SERVERS
from plugway.search import Search, stem
from plugway.secret import Redactor, Vault

QUERIES = {
    "what did I spend on groceries": "ledger.search_transactions", "find a recipe with chickpeas": "recipes.search_recipes",
    "what can I cook in 20 minutes": "recipes.search_recipes", "make a shopping list for dinner": "recipes.shopping_list",
    "which plants need water": "garden.what_to_water", "I watered the tomatoes": "garden.log_watering",
    "will it rain tomorrow": "weather.forecast", "is there frost tonight": "weather.frost_warning", "when is sunset": "weather.sun_times",
    "send an email to Maya": "postbox.send_mail", "any new messages": "postbox.list_unread", "delete spam": "postbox.empty_spam",
    "who borrowed my book": "library.list_loans", "lend a novel to a friend": "library.lend_book",
    "find pictures of the beach": "photos.search_photos", "remove duplicate photos": "photos.find_duplicates",
    "train from Vienna to Graz": "trips.train_times", "what should I pack": "trips.packing_list", "cancel my journey": "trips.cancel_trip",
    "whose turn is it to clean the kitchen": "chores.list_chores", "the dishes are done": "chores.mark_done",
    "run the unit tests": "workbench.run_tests", "why did the build fail": "workbench.read_log", "ship version 2 to production": "workbench.deploy",
    "set a monthly budget for eating out": "ledger.set_budget"}


async def demo_search(data: Path) -> Search:
    vault = Vault(data)
    apps = Apps(DB(data / "a.sqlite"), Bus(), vault, Redactor())
    for slug, server in SERVERS.items():
        tools = [t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in await server.list_tools()]
        assert 6 <= len(tools) <= 14
        app = apps.create({"slug": slug, "name": server.name})
        apps.store_reading(app["id"], {"server": slug, "version": "1", "guide": server.instructions or "", "tools": tools})
    return Search(apps, lambda: [])


async def test_plain_questions(tmp_path: Path) -> None:
    search = await demo_search(tmp_path)
    assert len(QUERIES) == 25
    missed = {q: [t.ref for t in search.find(q, lambda t: True, 3)] for q, want in QUERIES.items()
              if want not in [t.ref for t in search.find(q, lambda t: True, 3)]}
    assert len(missed) <= 2, missed


async def test_exact_names_come_first(tmp_path: Path) -> None:
    search = await demo_search(tmp_path)
    everything = [t for a in search.apps.all() for t in search.apps.tools(a["id"])]
    assert [t.ref for t in everything if t not in search.find(f"{t.app} {t.name}", lambda t: True, 2)] == []


async def test_limits_and_hidden_tools(tmp_path: Path) -> None:
    search = await demo_search(tmp_path)
    assert len(search.find("list", lambda t: True, 5)) == 5
    assert all(t.app == "photos" for t in search.find("list albums", lambda t: t.app == "photos", 25))
    assert search.find("xyzzy", lambda t: True) == [] == search.find("the of a", lambda t: True)


def test_stems_meet() -> None:
    for words in ("note notes", "search searches searching searched", "bake baking baked", "stop stopping", "story stories", "plan planning"):
        assert len({stem(w) for w in words.split()}) == 1, words
