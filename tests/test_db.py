"""The database file through its life: new, filled, updated, too new; and the log's clean-up."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from harness import Clock, Site, running
from fake_mcp import FakeApp, Fakes
from plugway.db import DB
from plugway.schema import MIGRATIONS

NEXT = "ALTER TABLE apps ADD COLUMN extra TEXT NOT NULL DEFAULT 'x'; CREATE TABLE more(id INTEGER PRIMARY KEY);"


def version(path: Path) -> int:
    c = sqlite3.connect(path)
    try:
        return int(c.execute("PRAGMA user_version").fetchone()[0])
    finally:
        c.close()


def test_from_nothing(tmp_path: Path) -> None:
    DB(tmp_path / "a.sqlite", [*MIGRATIONS, NEXT])
    assert version(tmp_path / "a.sqlite") == len(MIGRATIONS) + 1 and not list(tmp_path.glob("*.bak"))
    assert (tmp_path / "a.sqlite").stat().st_mode & 0o777 == 0o600


def test_a_filled_database_is_updated_and_backed_up(tmp_path: Path) -> None:
    path = tmp_path / "a.sqlite"
    db = DB(path)
    db.insert("apps", {"slug": "notes", "name": "Notes", "created_at": 1})
    db.conn().close()
    new = DB(path, [*MIGRATIONS, NEXT])
    assert new.one("SELECT slug, extra FROM apps") == {"slug": "notes", "extra": "x"}
    backup = tmp_path / f"a.sqlite.v{len(MIGRATIONS)}.bak"
    assert version(backup) == len(MIGRATIONS) and backup.stat().st_mode & 0o777 == 0o600


def test_a_broken_update_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "a.sqlite"
    DB(path).insert("apps", {"slug": "notes", "name": "Notes", "created_at": 1})
    with pytest.raises(sqlite3.Error):
        DB(path, [*MIGRATIONS, "CREATE TABLE half(id INTEGER); CREATE TABLE half(id INTEGER);"])
    assert version(path) == len(MIGRATIONS)
    assert DB(path).val("SELECT COUNT(*) FROM sqlite_master WHERE name='half'") == 0


def test_a_newer_database_is_refused(tmp_path: Path) -> None:
    DB(tmp_path / "a.sqlite", [*MIGRATIONS, NEXT])
    with pytest.raises(RuntimeError, match="newer Plugway"):
        DB(tmp_path / "a.sqlite")


async def test_everything_survives_a_restart(tmp_path: Path, fakes: Fakes, clock: Clock) -> None:
    fake = fakes.add("notes", key="notes-key-0123456789")
    async with running(tmp_path / "data", fakes, clock) as s:
        await s.sign_up()
        await s.plug(fake, note="Careful.")
        await s.rule("notes.write_note", "block")
        agent, session = await s.agent(), s.token
        await agent.call("notes.search_notes", query="x")
    async with running(tmp_path / "data", fakes, clock) as s:
        s.token, agent.site = session, s
        assert (await s("GET", "/apps"))["apps"][0]["note"] == "Careful."
        assert await agent.call("notes.search_notes", query="x") == "search_notes ran"
        assert (await agent.call("notes.write_note", id="1")).startswith("NOT DONE")
        assert len((await s("GET", "/calls"))["calls"]) == 3


async def test_clean_up(site: Site, notes: FakeApp, clock: Clock) -> None:
    agent = await site.agent()
    await agent.call("notes.search_notes", query="old and private")
    await site("DELETE", "/apps/notes")
    await site("PATCH", "/settings", {"log_days": 7})
    clock.ahead += 8 * 86400
    site.core.clean_up()
    assert (await site("GET", "/calls"))["calls"] == []
    assert "private" not in str(site.core.db.q("SELECT * FROM calls"))
    assert sum(d["calls"] for d in (await site("GET", "/usage?days=30"))["days"]) == 1
    assert len((await site("GET", "/trash"))["apps"]) == 1
    clock.ahead += 24 * 86400
    site.core.clean_up()
    assert site.core.db.q("SELECT * FROM calls") == [] and site.core.apps.rows == {}
