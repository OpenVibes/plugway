"""`changes`, time ranges on list tools/routes, 0.1.1 compatibility, migration roundtrip, tombstones,
access control, and transaction atomicity (docs/CHANGES.md)."""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from fake_helper import FakeHelper
from fake_mcp import FakeApp, Fakes, SocketServer, short_dir
from harness import API, EMAIL, PASSWORD, Agent, Clock, Site, running
from plugway.actor import Actor
from plugway.agent_tools import COMPACT
from plugway.app import create_app
from plugway.config import Settings
from power_site import helper, plug, quiet  # noqa: F401

DATA = Path(__file__).parent / "data"
OLD_DB = DATA / "plugway-0.1.1.db"
OLD_ANSWERS = DATA / "plugway-0.1.1-answers.json"
OLD_CODE = Path(__file__).resolve().parents[2] / "_old" / "plugway"
ROW_FIELDS = {"id", "at", "kind", "object", "title", "actor", "summary", "can_undo", "undone"}
DAY = 86400


class FixedClock:
    def __init__(self, iso_str: str) -> None:
        self.t = datetime.fromisoformat(iso_str).timestamp()

    def set(self, iso_str: str) -> None:
        self.t = datetime.fromisoformat(iso_str).timestamp()

    def advance(self, seconds: float) -> None:
        self.t += seconds

    def __call__(self) -> float:
        return self.t


async def _open_old(tmp_path: Path, now_iso: str | None = None):
    answers = json.loads(OLD_ANSWERS.read_text())
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(OLD_DB, data_dir / "plugway.sqlite")
    clk = FixedClock(now_iso or answers["now"])
    fakes = Fakes()
    fakes.add("notes", guide="Your notes. Search before you write.")
    fakes.add("diary", guide="Personal diary.")
    return data_dir, answers, clk, fakes


# ---------------------------------------------------------------- 0.1.1 compatibility & honest derivation


async def test_old_answers_unchanged_over_rest_and_mcp(tmp_path: Path) -> None:
    data_dir, answers, clk, fakes = await _open_old(tmp_path)
    toks = answers["tokens"]
    async with running(data_dir, fakes, clk, tz=answers["tz"]) as s:
        s.token = toks["session"]
        for name, path in (
            ("apps", "/apps"),
            ("app_notes", "/apps/notes"),
            ("sets", "/sets"),
            ("profiles", "/profiles"),
            ("preview", "/profiles/1/preview"),
            ("instructions", "/instructions"),
            ("calls", "/calls"),
            ("activity", "/activity"),
            ("trash", "/trash"),
            ("tools", "/tools"),
            ("approvals", "/approvals?status=all"),
            ("keys", "/keys"),
            ("usage", "/usage?days=7"),
        ):
            got = await s("GET", path)
            if name == "instructions":                    # the one difference on purpose: 500 words instead of 400
                assert got.pop("limit_words") == 500 and answers["rest"][name].pop("limit_words") == 400
            assert got == answers["rest"][name], f"REST diff in {name}"

        agent = Agent(s, toks["agent"], s.core.auth.check(toks["agent"])[2])
        full = Agent(s, toks["full"], s.core.auth.check(toks["full"])[2])
        hello_agent = await agent.start("test-agent", "1.0")
        assert hello_agent["instructions"] == answers["mcp"]["agent_instructions"]
        assert "`changes`" not in hello_agent["instructions"]
        assert await agent.tools() == answers["mcp"]["agent_tools"]
        assert await full.tools() == answers["mcp"]["full_tools"]
        assert await agent.do("apps") == answers["mcp"]["agent_apps"]
        assert await agent.do("find_tools", query="search notes") == answers["mcp"]["agent_find"]

        # Full key's own instructions DO mention changes; agent's never do.
        hello_full = await full.start("full-agent", "1.0")
        assert "`changes`" in hello_full["instructions"] and "plugway.changes" in hello_full["instructions"]

        # Existing management list tools without from/to match 0.1.1 identically.
        assert await full.call("plugway.recent_calls", limit=20) == answers["mcp"]["full_recent_calls"]
        assert await full.call("plugway.recent_activity", limit=20) == answers["mcp"]["full_recent_activity"]
        assert await full.call("plugway.list_apps") == answers["mcp"]["full_list_apps"]
        assert await full.call("plugway.list_sets") == answers["mcp"]["full_list_sets"]


async def test_old_db_changes_derivation_and_tombstones(tmp_path: Path) -> None:
    data_dir, answers, clk, fakes = await _open_old(tmp_path)
    async with running(data_dir, fakes, clk, tz=answers["tz"]) as s:
        got = await s("GET", "/changes?limit=200", token=answers["tokens"]["read"])
        assert got["next_cursor"] is None
        rows = got["changes"]
        assert rows
        assert [r["at"] for r in rows] == sorted((r["at"] for r in rows), reverse=True)
        for r in rows:
            assert ROW_FIELDS <= set(r)
            assert r["at"].endswith("+05:30")
            assert r["kind"].startswith("plugway.")
            assert set(r["actor"]) == {"type", "name", "via"}

        kinds = {r["kind"] for r in rows}
        assert {
            "plugway.app.created", "plugway.app.updated", "plugway.app.deleted",
            "plugway.set.created", "plugway.profile.created", "plugway.profile.deleted",
            "plugway.policy.updated", "plugway.instructions.updated",
            "plugway.activity.recorded",
        } <= kinds

        # Old untyped rows (e.g. settings, keys, set switch, purge) get honest general kind & empty object/title.
        untyped = [r for r in rows if r["kind"] == "plugway.activity.recorded"]
        assert untyped and all(r["object"] == "" and r["title"] == "" for r in untyped)

        # Tombstone expiry at 2026-12-25: 1d-old trash/deleted stay visible; 35d/40d-old are gone.
        titles = {r["title"] for r in rows}
        assert "Recent-Trash" in titles or "Recent Trash" in titles or any("recent-trash" in r["summary"].lower() for r in rows)
        assert "Temp Profile" in titles
        assert "Expired-Trash" not in titles and "Expired Trash" not in titles
        assert not any("expired-trash" in r["summary"].lower() for r in rows)
        assert "Old Profile" not in titles and "Old Set" not in titles

        # Call arguments from 0.1.1 never appear in changes.
        assert "SECRET_CALL_ARG_DEC15" not in json.dumps(rows)


async def test_migration_roundtrip_old_new_old_new(tmp_path: Path) -> None:
    if not OLD_CODE.is_dir():
        pytest.skip("untouched _old/plugway copy is not present (e.g. inside Docker image)")
    data_dir, answers, clk, fakes = await _open_old(tmp_path)
    toks = answers["tokens"]

    # 1) Open 0.1.1 DB with 0.1.2 and write new records.
    async with running(data_dir, fakes, clk, tz=answers["tz"]) as s:
        s.token = toks["session"]
        await s("POST", "/sets", {"name": "Added on 0.1.2", "apps": ["notes"]})
        await s("POST", "/profiles", {"name": "Profile 0.1.2"})
        s.core.db.conn().execute("PRAGMA wal_checkpoint(TRUNCATE)")

    db_file = data_dir / "plugway.sqlite"
    con = sqlite3.connect(str(db_file))
    assert con.execute("PRAGMA user_version").fetchone()[0] == 2
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    con.close()

    # 2) Open the SAME migrated DB with the REAL untouched _old/plugway (0.1.1) and read + write.
    script = f"""
import asyncio, sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0, {str(OLD_CODE)!r})
sys.path.insert(0, {str(OLD_CODE / 'tests')!r})
import plugway
assert "_old/plugway" in plugway.__file__, plugway.__file__
assert plugway.__version__ == "0.1.1", plugway.__version__
from fake_mcp import Fakes
from harness import running

async def run():
    t = datetime.fromisoformat("2026-12-25T10:15:00+05:30").timestamp()
    async with running(Path({str(data_dir)!r}), Fakes(), lambda: t, tz="Asia/Kolkata") as s:
        s.token = {toks['session']!r}
        sets = [x["name"] for x in (await s("GET", "/sets"))["sets"]]
        assert "Writing" in sets and "Added on 0.1.2" in sets, sets
        profs = [x["name"] for x in (await s("GET", "/profiles"))["profiles"]]
        assert "Profile 0.1.2" in profs, profs
        await s("POST", "/sets", {{"name": "Written after rollback", "apps": ["notes"]}})
        await s("PATCH", "/settings", {{"ask_wait_s": 25}})
        s.core.db.conn().execute("PRAGMA wal_checkpoint(TRUNCATE)")

asyncio.run(run())
"""
    proc = subprocess.run([sys.executable, "-c", script], cwd=str(tmp_path), capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr

    # 3) Reopen with 0.1.2: integrity ok, user_version still 2, rollback writes appear in changes.
    con = sqlite3.connect(str(db_file))
    assert con.execute("PRAGMA user_version").fetchone()[0] == 2
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    con.close()

    clk.set("2026-12-25T10:20:00+05:30")
    async with running(data_dir, fakes, clk, tz=answers["tz"]) as s:
        s.token = toks["session"]
        sets = {x["name"] for x in (await s("GET", "/sets"))["sets"]}
        assert {"Writing", "Morning", "Added on 0.1.2", "Written after rollback"} <= sets
        ch = (await s("GET", "/changes?limit=200"))["changes"]
        pairs = {(c["kind"], c["title"]) for c in ch}
        assert ("plugway.set.created", "Added on 0.1.2") in pairs
        assert ("plugway.set.created", "Written after rollback") in pairs
        assert ("plugway.profile.created", "Profile 0.1.2") in pairs


# ---------------------------------------------------------------- kinds, actors, undo, rename


async def test_every_change_kind_actor_and_rename_undo(site: Site, notes: FakeApp, fakes: Fakes) -> None:
    full = await site.agent("full", name="OpsKey")
    # Web cookie login to test actor via=web
    r = await site.http.post(API + "/auth/login", json={"email": EMAIL, "password": PASSWORD})
    cookie = {"Cookie": f"pws={r.json()['token']}", "X-Plugway": "1"}
    site.http.cookies.clear()

    # 1) Web person creates profile, renames it, then undoes rename -> title returns to Alpha.
    prof = (await site.http.post(API + "/profiles", json={"name": "Alpha"}, headers=cookie)).json()["profile"]
    await site.http.patch(f"{API}/profiles/{prof['id']}", json={"name": "Beta"}, headers=cookie)
    act_id = (await site("GET", "/activity"))["items"][0]["id"]
    await site("POST", f"/activity/{act_id}/undo")

    # 2) Full key over REST (cli -> via=api) updates profile policy & settings; over MCP (via=mcp) sets instructions & set.
    await site("PUT", "/profiles/1/policies", {"policies": [{"ref": "notes.write_note", "policy": "block"}]}, token=full.token)
    await site("PATCH", "/settings", {"log_days": 45}, token=full.token)
    await full.call("plugway.set_instructions", text="Short answers.")
    await full.call("plugway.save_set", name="Focus", apps=["notes"])
    await full.call("plugway.switch_set", name="Focus", on=True)

    # 3) Person creates, renames, changes profile on, and revokes a key.
    k = (await site("POST", "/keys", {"name": "TempKey", "scope": "agent"}))["key"]
    await site("PATCH", f"/keys/{k['id']}", {"name": "TempKey2"})
    await site("PATCH", f"/keys/{k['id']}", {"profile_id": prof["id"]})
    await site("DELETE", f"/keys/{k['id']}")

    # 4) App disconnect, connect, unplug, restore, unplug, purge.
    extra = await site.plug(fakes.add("extra"))
    await site("POST", "/apps/extra/disconnect")
    await site("POST", "/apps/extra/connect")
    await site("DELETE", "/apps/extra")
    await site("POST", f"/trash/{extra['id']}/restore")
    await site("DELETE", "/apps/extra")
    await site("DELETE", f"/trash/{extra['id']}")

    # 5) System actor (Plugway itself): outside start/stop notice + set auto-off.
    site.core.control.on_noticed(site.core.apps.get("notes"), "Notes was started outside Plugway.")
    site.core.control.on_noticed(site.core.apps.get("notes"), "Notes was stopped outside Plugway.")

    # 6) Agent calls are NOT changes.
    before = len((await site("GET", "/changes?limit=200"))["changes"])
    assert await full.call("notes.search_notes", query="hello") == "search_notes ran"
    rows = (await site("GET", "/changes?limit=200"))["changes"]
    assert len(rows) == before

    # Check profile rename + undo titles at each moment.
    p_rows = [c for c in rows if c["object"] == f"profile:{prof['id']}"]
    assert [(c["kind"], c["title"]) for c in p_rows] == [
        ("plugway.profile.updated", "Alpha"),
        ("plugway.profile.updated", "Beta"),
        ("plugway.profile.created", "Alpha"),
    ]
    assert p_rows[-1]["actor"] == {"type": "me", "name": "Maya", "via": "web"}
    assert p_rows[0]["actor"] == {"type": "me", "name": "Maya", "via": "phone"}

    # Check actor types & vias.
    by_kind = {}
    for c in rows:
        by_kind.setdefault(c["kind"], []).append(c)

    assert by_kind["plugway.settings.updated"][0]["actor"] == {"type": "agent", "name": "OpsKey", "via": "api"}
    assert by_kind["plugway.policy.updated"][0]["actor"] == {"type": "agent", "name": "OpsKey", "via": "api"}
    assert by_kind["plugway.instructions.updated"][0]["actor"] == {"type": "agent", "name": "OpsKey", "via": "mcp"}
    assert by_kind["plugway.set.created"][0]["actor"] == {"type": "agent", "name": "OpsKey", "via": "mcp"}
    assert by_kind["plugway.set.switched"][0]["actor"] == {"type": "agent", "name": "OpsKey", "via": "mcp"}
    assert by_kind["plugway.app.started"][0]["actor"] == {"type": "app", "name": "Plugway", "via": "system"}
    assert by_kind["plugway.app.stopped"][0]["actor"] == {"type": "app", "name": "Plugway", "via": "system"}
    assert by_kind["plugway.app.restored"][0]["object"] == f"app:{extra['id']}"
    assert by_kind["plugway.app.purged"][0]["object"] == f"app:{extra['id']}"
    assert by_kind["plugway.key.deleted"][0]["object"] == f"key:{k['id']}"
    assert by_kind["plugway.key.deleted"][0]["title"] == "TempKey2"


async def test_power_and_set_tick_changes(tmp_path: Path, fakes: Fakes, clock: Clock, helper: FakeHelper) -> None:
    async with running(tmp_path / "data", fakes, clock, power=str(helper.path)) as s:
        await s.sign_up()
        await plug(s, helper, fakes.add("notes"))
        set_id = (await s("POST", "/sets", {"name": "Evening", "apps": ["notes"], "idle_minutes": 30}))["set"]["id"]
        await s("POST", f"/sets/{set_id}/switch", {"on": True})
        await quiet(s, 31)
        await s("POST", "/apps/notes/power", {"on": True})
        await s("POST", "/apps/notes/power", {"on": False})

        rows = (await s("GET", "/changes?limit=100"))["changes"]
        assert any(c["kind"] == "plugway.set.switched" and c["actor"] == {"type": "app", "name": "Plugway", "via": "system"} for c in rows)
        assert any(c["kind"] == "plugway.app.started" and c["object"] == f"app:{s.core.apps.get('notes')['id']}" for c in rows)
        assert any(c["kind"] == "plugway.app.stopped" and c["object"] == f"app:{s.core.apps.get('notes')['id']}" for c in rows)


# ---------------------------------------------------------------- access control & six tools unchanged


async def test_who_may_see_changes_and_six_tools_stay_six(site: Site, notes: FakeApp) -> None:
    agent = await site.agent("agent", name="PlainAgent")
    read_k = await site.agent("read", name="DashRead")
    full = await site.agent("full", name="AdminFull")

    # REST: nobody/wrong -> 401; agent -> 403; read/full/session -> 200.
    assert (await site.http.get(API + "/changes")).status_code == 401
    assert (await site.http.get(API + "/changes", headers={"Authorization": "Bearer pwk_bad"})).status_code == 401
    assert (await site.http.get(API + "/changes", headers={"Authorization": f"Bearer {agent.token}"})).status_code == 403
    for tok in (read_k.token, full.token, site.token):
        r = await site.http.get(API + "/changes", headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 200 and "changes" in r.json() and "next_cursor" in r.json()

    # MCP: read key -> 403 at /mcp.
    r_read = await site.http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                                  headers={"Authorization": f"Bearer {read_k.token}"})
    assert r_read.status_code == 403

    # MCP: agent key sees exact 6 COMPACT tools unchanged, no changes in instructions/find_tools/call.
    a_hello = await agent.start()
    assert "`changes`" not in a_hello["instructions"]
    assert await agent.tools() == COMPACT
    assert len(await agent.tools()) == 6
    assert "plugway" not in await agent.do("find_tools", query="changes activity what happened", limit=25)
    assert (await agent.call("plugway.changes")).startswith("FAILED: ")
    assert (await agent.call("changes")).startswith("FAILED: ")
    assert (await agent.call("plugway.recent_activity")).startswith("FAILED: ")
    assert (await agent.do("describe_tools", tools=["plugway.changes"])).startswith("FAILED: ")

    # MCP: full key still gets exact 6 COMPACT tools in tools/list, reaches plugway.changes via find/describe/call.
    f_hello = await full.start()
    assert "`changes`" in f_hello["instructions"]
    assert await full.tools() == COMPACT
    assert "plugway.changes" in await full.do("find_tools", query="changes", app="plugway")
    desc = await full.do("describe_tools", tools=["plugway.changes"])
    for prop in ("from", "to", "kinds", "actor", "limit", "cursor"):
        assert f'"{prop}"' in desc
    res = await full.raw("call", tool="plugway.changes", arguments={"from": "last 7 days", "limit": 5})
    assert not res["isError"]
    parsed = json.loads(res["content"][0]["text"])
    assert set(parsed) == {"changes", "next_cursor"} and parsed["changes"]
    assert ROW_FIELDS <= set(parsed["changes"][0])

    # Read-only profile with a full key can still call plugway.changes; blocking plugway.changes refuses it.
    ro_prof = (await site("POST", "/profiles", {"name": "RO", "read_only": True}))["profile"]
    ro_full = await site.agent("full", profile_id=ro_prof["id"], name="ROFull")
    res_ro = await ro_full.raw("call", tool="plugway.changes", arguments={"limit": 5})
    assert not res_ro["isError"] and "changes" in json.loads(res_ro["content"][0]["text"])
    await site.rule("plugway.changes", "block", ro_prof["id"])
    assert (await ro_full.call("plugway.changes")).startswith("NOT DONE: ")

    # Revoked read key -> 401 immediately.
    await site("DELETE", f"/keys/{read_k.key['id']}")
    assert (await site.http.get(API + "/changes", headers={"Authorization": f"Bearer {read_k.token}"})).status_code == 401


# ---------------------------------------------------------------- ranges, PLUGWAY_TZ, filters, pagination


async def test_ranges_tz_and_inclusive_to_on_all_lists(tmp_path: Path) -> None:
    data_dir, answers, clk, fakes = await _open_old(tmp_path)
    toks = answers["tokens"]
    async with running(data_dir, fakes, clk, tz="Asia/Kolkata") as s:
        full = Agent(s, toks["full"], s.core.auth.check(toks["full"])[2])
        read_tok = toks["read"]

        # 1) changes: yesterday (Dec 24) vs today (Dec 25) vs last 7 days, and PLUGWAY_TZ deciding "today"
        y_ch = (await s("GET", "/changes?from=yesterday&limit=200", token=read_tok))["changes"]
        t_ch = (await s("GET", "/changes?from=today&limit=200", token=read_tok))["changes"]
        assert y_ch and all(c["at"].startswith("2026-12-24") and c["at"].endswith("+05:30") for c in y_ch)
        assert t_ch and all(c["at"].startswith("2026-12-25") and c["at"].endswith("+05:30") for c in t_ch)

        # 01:30 IST on Dec 25 is 20:00 UTC on Dec 24: MUST count as "today" in Asia/Kolkata!
        clk.set("2026-12-25T01:30:00+05:30")
        early_id = s.core.activity.add(
            Actor("Maya", "web", person=True, user_id=1), "Early morning note.",
            kind="plugway.settings.updated", obj="", title="Settings",
        )
        clk.set(answers["now"])
        t_ch_after = (await s("GET", "/changes?from=today&limit=200", token=read_tok))["changes"]
        assert early_id in {c["id"] for c in t_ch_after}
        y_ch_after = (await s("GET", "/changes?from=yesterday&limit=200", token=read_tok))["changes"]
        assert early_id not in {c["id"] for c in y_ch_after}
        s.core.db.x("DELETE FROM activity WHERE id=?", (early_id,))

        # Inclusive end of `to` to the exact second (sub-second timestamp .7 must still match `to=at`!).
        target_id = t_ch[0]["id"]
        target_at = t_ch[0]["at"]
        s.core.db.x("UPDATE activity SET at=at+0.7 WHERE id=?", (target_id,))
        r_hit = await s.http.get(API + "/changes", params={"from": target_at, "to": target_at},
                                 headers={"Authorization": f"Bearer {read_tok}"})
        assert target_id in {c["id"] for c in r_hit.json()["changes"]}
        one_sec_before = "2026-12-25T08:29:59+05:30"
        r_miss = await s.http.get(API + "/changes", params={"from": "2026-12-25T00:00:00+05:30", "to": one_sec_before},
                                  headers={"Authorization": f"Bearer {read_tok}"})
        assert target_id not in {c["id"] for c in r_miss.json()["changes"]}

        # 2) activity & recent_activity: yesterday vs today
        assert len((await s("GET", "/activity?from=today", token=read_tok))["items"]) == len(t_ch)
        ra_today = await full.call("plugway.recent_activity", **{"from": "today"})
        assert "Diary" in ra_today and "Morning" in ra_today and "Keep brief" not in ra_today
        ra_empty = await full.call("plugway.recent_activity", **{"from": "2025-01-01", "to": "2025-01-02"})
        assert "No changes in that time range" in ra_empty

        # 3) apps & list_apps: notes added Dec 15, diary added Dec 25
        dec15_apps = [a["slug"] for a in (await s("GET", "/apps?from=2026-12-15&to=2026-12-15", token=read_tok))["apps"]]
        today_apps = [a["slug"] for a in (await s("GET", "/apps?from=today", token=read_tok))["apps"]]
        assert dec15_apps == ["notes"] and today_apps == ["diary"]
        assert "diary" in await full.call("plugway.list_apps", **{"from": "today"})
        assert "notes" not in await full.call("plugway.list_apps", **{"from": "today"})
        assert "No apps match that time range" in await full.call("plugway.list_apps", **{"from": "yesterday"})

        # 4) sets & list_sets: Writing added Dec 15, Morning added Dec 25
        assert [x["name"] for x in (await s("GET", "/sets?from=2026-12-15&to=2026-12-15", token=read_tok))["sets"]] == ["Writing"]
        assert [x["name"] for x in (await s("GET", "/sets?from=today", token=read_tok))["sets"]] == ["Morning"]
        assert "Morning" in await full.call("plugway.list_sets", **{"from": "today"})
        assert "Writing" not in await full.call("plugway.list_sets", **{"from": "today"})
        assert "No sets match that time range" in await full.call("plugway.list_sets", **{"from": "yesterday"})

        # 5) calls & recent_calls: Dec 15, Dec 24, Dec 25
        y_calls = (await s("GET", "/calls?from=yesterday", token=read_tok))["calls"]
        d15_calls = (await s("GET", "/calls?from=2026-12-15&to=2026-12-15", token=read_tok))["calls"]
        assert [c["tool"] for c in y_calls] == ["read_note"]
        assert [c["tool"] for c in d15_calls] == ["search_notes"]
        rc_y = await full.call("plugway.recent_calls", **{"from": "yesterday"})
        assert "notes.read_note" in rc_y and "diary.search_notes" not in rc_y
        assert "No calls match that time range" in await full.call("plugway.recent_calls", **{"from": "2025-01-01", "to": "2025-01-02"})

        # 6) Bad time -> 400 over REST, isError over MCP, both listing what works ("last 7 days").
        for path in ("/changes", "/activity", "/calls", "/apps", "/sets"):
            bad = await s.http.get(API + path, params={"from": "someday maybe"}, headers={"Authorization": f"Bearer {read_tok}"})
            assert bad.status_code == 400 and "last 7 days" in bad.json()["detail"], (path, bad.text)
        for tool_name in ("plugway.changes", "plugway.recent_activity", "plugway.recent_calls", "plugway.list_apps", "plugway.list_sets"):
            bad_mcp = await full.raw("call", tool=tool_name, arguments={"from": "someday maybe"})
            assert bad_mcp["isError"] and "last 7 days" in bad_mcp["content"][0]["text"], (tool_name, bad_mcp)


async def test_kinds_actor_and_cursor_pagination(site: Site, notes: FakeApp, fakes: Fakes) -> None:
    full = await site.agent("full", name="PagerKey")
    for n in range(5):
        await site("POST", "/sets", {"name": f"Set {n}", "apps": ["notes"]})
    await full.call("plugway.set_instructions", text="Hello.")

    # Tie all timestamps to the exact same second so cursor pagination MUST use id as tiebreaker.
    site.core.db.x("UPDATE activity SET at=?", (site.clock(),))

    # Walk all pages with limit=2 (including tied timestamps!) and match limit=200 exactly.
    all_rows = (await site("GET", "/changes?limit=200"))["changes"]
    assert len(all_rows) >= 7
    seen, cursor = [], None
    while True:
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        r = await site.http.get(API + "/changes", params=params, headers={"Authorization": f"Bearer {site.token}"})
        assert r.status_code == 200
        body = r.json()
        assert "next_cursor" in body
        seen.extend(body["changes"])
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert [c["id"] for c in seen] == [c["id"] for c in all_rows]

    # Bad cursor -> 400 / isError.
    assert (await site.http.get(API + "/changes?cursor=not-a-number", headers={"Authorization": f"Bearer {site.token}"})).status_code == 400
    assert (await site.http.get(API + "/changes?cursor=0", headers={"Authorization": f"Bearer {site.token}"})).status_code == 400
    bad_cur = await full.raw("call", tool="plugway.changes", arguments={"cursor": "bad"})
    assert bad_cur["isError"]

    # kinds whole-part filtering (string and list over MCP, with and without plugway. prefix).
    s1 = (await site("GET", "/changes?kinds=set"))["changes"]
    s2 = (await site("GET", "/changes?kinds=plugway.set"))["changes"]
    s3 = json.loads(await full.call("plugway.changes", kinds=["set.created"]))["changes"]
    assert len(s1) == 5 and [c["id"] for c in s1] == [c["id"] for c in s2] == [c["id"] for c in s3]
    assert (await site("GET", "/changes?kinds=se"))["changes"] == []
    assert (await site("GET", "/changes?kinds=set.cre"))["changes"] == []
    assert len((await site("GET", "/changes?kinds=plugway&limit=200"))["changes"]) == len(all_rows)
    both = json.loads(await full.call("plugway.changes", kinds=["set", "instructions"]))["changes"]
    assert len(both) == 6

    # actor filter (by type and case-insensitive name).
    by_agent = (await site("GET", "/changes?actor=agent"))["changes"]
    by_name = (await site("GET", "/changes?actor=pagerkey"))["changes"]
    assert len(by_agent) == len(by_name) == 1 and by_agent[0]["kind"] == "plugway.instructions.updated"
    assert all(c["actor"]["type"] == "me" for c in (await site("GET", "/changes?actor=me"))["changes"])


# ---------------------------------------------------------------- 30-day tombstones & clock +45d


async def test_tombstones_stay_30_days_then_expire_and_restored_stays(site: Site, notes: FakeApp, fakes: Fakes, clock: Clock) -> None:
    app_trash = await site.plug(fakes.add("trashme"))
    app_purge = await site.plug(fakes.add("purgeme"))
    app_keep = await site.plug(fakes.add("keepme"))
    prof_del = (await site("POST", "/profiles", {"name": "GoneProf"}))["profile"]
    prof_res = (await site("POST", "/profiles", {"name": "BackProf"}))["profile"]
    set_del = (await site("POST", "/sets", {"name": "GoneSet", "apps": []}))["set"]
    set_res = (await site("POST", "/sets", {"name": "BackSet", "apps": []}))["set"]
    key_del = (await site("POST", "/keys", {"name": "GoneKey", "scope": "agent"}))["key"]
    key_live = (await site("POST", "/keys", {"name": "LiveKey", "scope": "agent"}))["key"]

    # Delete them all at day 0.
    await site("DELETE", "/apps/trashme")
    await site("DELETE", "/apps/purgeme")
    await site("DELETE", "/apps/keepme")
    await site("DELETE", f"/profiles/{prof_del['id']}")
    await site("DELETE", f"/profiles/{prof_res['id']}")
    undo_prof = (await site("GET", "/activity"))["items"][0]["id"]
    await site("DELETE", f"/sets/{set_del['id']}")
    await site("DELETE", f"/sets/{set_res['id']}")
    undo_set = (await site("GET", "/activity"))["items"][0]["id"]
    await site("DELETE", f"/keys/{key_del['id']}")

    # Restore keepme, BackProf, BackSet on day 1.
    clock.ahead += 1 * DAY
    await site("POST", f"/trash/{app_keep['id']}/restore")
    await site("POST", f"/activity/{undo_prof}/undo")
    await site("POST", f"/activity/{undo_set}/undo")

    # Purge purgeme on day 10 -> purge tombstone must stay visible until day 40!
    clock.ahead += 9 * DAY
    await site("DELETE", f"/trash/{app_purge['id']}")

    # At day 29 (29d after day-0 deletes, 19d after purge): EVERYTHING is still visible!
    clock.ahead += 19 * DAY
    ch29 = (await site("GET", "/changes?limit=200"))["changes"]
    objs29 = {c["object"] for c in ch29}
    assert {
        f"app:{app_trash['id']}", f"app:{app_purge['id']}", f"app:{app_keep['id']}",
        f"profile:{prof_del['id']}", f"profile:{prof_res['id']}",
        f"set:{set_del['id']}", f"set:{set_res['id']}",
        f"key:{key_del['id']}", f"key:{key_live['id']}",
    } <= objs29

    # At day 32 (32d after day-0 deletes, 22d after purge):
    # - trashme, GoneProf, GoneSet, GoneKey are GONE from changes (even BEFORE clean_up runs!).
    # - purgeme's purge row (day 10, 22d old) is STILL visible!
    # - Restored keepme (all 3 rows!), BackProf (all 3 rows!), BackSet (all 3 rows!) & LiveKey STAY visible!
    clock.ahead += 3 * DAY
    ch32 = (await site("GET", "/changes?limit=200"))["changes"]
    objs32 = {c["object"] for c in ch32}
    for gone in (f"app:{app_trash['id']}", f"profile:{prof_del['id']}", f"set:{set_del['id']}", f"key:{key_del['id']}"):
        assert gone not in objs32, gone
    assert any(c["object"] == f"app:{app_purge['id']}" and c["kind"] == "plugway.app.purged" for c in ch32)
    assert [c["kind"] for c in ch32 if c["object"] == f"app:{app_keep['id']}"] == [
        "plugway.app.restored", "plugway.app.deleted", "plugway.app.created"
    ]
    assert [c["kind"] for c in ch32 if c["object"] == f"profile:{prof_res['id']}"] == [
        "plugway.profile.restored", "plugway.profile.deleted", "plugway.profile.created"
    ]
    assert [c["kind"] for c in ch32 if c["object"] == f"set:{set_res['id']}"] == [
        "plugway.set.restored", "plugway.set.deleted", "plugway.set.created"
    ]
    assert f"key:{key_live['id']}" in objs32

    # At day 45 (35d after purge): purgeme is ALSO expired; restored and live objects still stay!
    clock.ahead += 13 * DAY
    site.core.clean_up()
    ch45 = (await site("GET", "/changes?limit=200"))["changes"]
    objs45 = {c["object"] for c in ch45}
    assert f"app:{app_purge['id']}" not in objs45
    assert f"app:{app_keep['id']}" in objs45 and f"profile:{prof_res['id']}" in objs45 and f"set:{set_res['id']}" in objs45


# ---------------------------------------------------------------- transaction atomicity & DB.after


async def test_transaction_atomicity_and_after_callbacks(site: Site, notes: FakeApp, fakes: Fakes, monkeypatch: pytest.MonkeyPatch) -> None:
    prof = (await site("POST", "/profiles", {"name": "TxProf"}))["profile"]
    srow = (await site("POST", "/sets", {"name": "TxSet", "apps": ["notes"]}))["set"]
    key_row = (await site("POST", "/keys", {"name": "TxKey", "scope": "agent"}))["key"]
    trash_app = await site.plug(fakes.add("txtrash"))
    await site("DELETE", "/apps/txtrash")

    db = site.core.db
    before_act = db.val("SELECT COUNT(*) FROM activity")
    before_profs = db.q("SELECT * FROM profiles ORDER BY id")
    before_sets = db.q("SELECT * FROM sets ORDER BY id")
    before_keys = db.q("SELECT * FROM keys ORDER BY id")
    before_pols = db.q("SELECT * FROM policies ORDER BY profile_id, app_id, tool")
    before_settings = db.q("SELECT * FROM settings ORDER BY k")
    before_apps = db.q("SELECT id, slug FROM apps ORDER BY id")

    published: list[str] = []
    real_publish = site.core.bus.publish
    site.core.bus.publish = lambda event, data=None: published.append(event)

    def boom(*a: Any, **k: Any) -> int:
        raise RuntimeError("disk full")

    monkeypatch.setattr(site.core.activity, "add", boom)
    who = Actor("Maya", "web", person=True, user_id=1)
    try:
        for fn in (
            lambda: site.core.profiles.create({"name": "Never"}, who),
            lambda: site.core.profiles.change(prof["id"], {"name": "Changed"}, who),
            lambda: site.core.profiles.delete(prof["id"], who),
            lambda: site.core.profiles.set_policies(1, [("notes.write_note", "block")], who),
            lambda: site.core.sets.create({"name": "NeverSet", "apps": []}, who),
            lambda: site.core.sets.change(srow["id"], {"name": "ChangedSet"}, who),
            lambda: site.core.sets.switch(srow["id"], True, who),
            lambda: site.core.sets.delete(srow["id"], who),
            lambda: site.core.ops.purge(trash_app["id"], who),
            lambda: site.core.manage.save_instructions(who, "Never saved"),
        ):
            with pytest.raises(RuntimeError, match="disk full"):
                fn()

        with pytest.raises(RuntimeError, match="disk full"):
            await site.core.revoke_key(key_row["id"], who)
        with pytest.raises(RuntimeError, match="disk full"):
            await site("POST", "/keys", {"name": "NeverKey", "scope": "agent"})
        with pytest.raises(RuntimeError, match="disk full"):
            await site("PATCH", f"/keys/{key_row['id']}", {"name": "RenamedKey"})
        with pytest.raises(RuntimeError, match="disk full"):
            await site("PATCH", "/settings", {"log_days": 99})
    finally:
        monkeypatch.undo()
        site.core.bus.publish = real_publish

    assert db.val("SELECT COUNT(*) FROM activity") == before_act
    assert db.q("SELECT * FROM profiles ORDER BY id") == before_profs
    assert db.q("SELECT * FROM sets ORDER BY id") == before_sets
    assert db.q("SELECT * FROM keys ORDER BY id") == before_keys
    assert db.q("SELECT * FROM policies ORDER BY profile_id, app_id, tool") == before_pols
    assert db.q("SELECT * FROM settings ORDER BY k") == before_settings
    assert db.q("SELECT id, slug FROM apps ORDER BY id") == before_apps
    assert trash_app["id"] in site.core.apps.rows
    assert site.core.prefs["log_days"] == 30
    assert site.core.welcome.own()["text"] == ""
    assert published == []

    # Committed transaction runs `DB.after()` only AFTER commit (in_transaction == False).
    states: list[bool] = []
    with db.tx():
        db.after(lambda: states.append(db.conn().in_transaction))
        assert states == []
    assert states == [False]


def test_the_greeting_has_room_for_a_household_of_apps() -> None:
    """26 apps with 12 words each stand uncut beside the sentence about `changes`, and everything stays under 1,000 tokens."""
    from types import SimpleNamespace

    from plugway.tokens import tokens
    from plugway.welcome import WHAT_HAPPENED, Welcome

    class Prefs:
        def get(self, _name):
            return None

    apps = [{"slug": f"app-{i}", "about": "One two three four five six seven eight nine ten eleven twelve",
             "about_by": "person", "note": ""} for i in range(26)]
    view = SimpleNamespace(direct=False, apps=apps)
    text = Welcome(Prefs()).text(view, full=True)          # type: ignore[arg-type]
    assert WHAT_HAPPENED in text and "…" not in text and text.count("twelve") == 26 and tokens(text) < 1000
    assert WHAT_HAPPENED not in Welcome(Prefs()).text(view)           # type: ignore[arg-type]


async def test_a_name_with_started_in_it_doesnt_decide(tmp_path) -> None:
    from plugway.config import Settings
    from plugway.core import Core
    core = Core(Settings(data=tmp_path))
    for text in ("Get started was stopped outside Plugway.", "Get started was started outside Plugway."):
        core.control.on_noticed({"id": 1, "slug": "get-started", "name": "Get started"}, text)
    assert [r["kind"] for r in core.db.q("SELECT kind FROM activity ORDER BY id")] == ["plugway.app.stopped", "plugway.app.started"]
