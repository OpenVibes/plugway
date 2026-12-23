"""The reports of `plugway scan`: keys stay hidden, the same address is one app, and 127.0.0.1 can be the server."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fake_mcp import Fakes
from harness import Site

KEY = "notes-key-0123456789"


def http(name: str, url: str, key: str = "", **more: Any) -> dict[str, Any]:
    return {"name": name, "transport": "http", "url": url, "auth": "bearer" if key else "none", "key": key, "has_key": bool(key), **more}


def report(*agents: tuple[str, list[dict[str, Any]]], name: str = "laptop") -> dict[str, Any]:
    return {"name": name, "os": "macOS", "agents": [{"agent": a, "path": f"~/.{a}.json", "entries": e} for a, e in agents]}


async def send(site: Site, body: dict[str, Any], want: int = 200) -> dict[str, Any]:
    full = await site.agent("full")
    return await site("POST", "/import/report", body, want=want, token=full.token)


async def add(site: Site, machine: int, *picks: tuple[str, str]) -> dict[str, Any]:
    return await site("POST", f"/import/{machine}/add", {"entries": [{"agent": a, "name": n} for a, n in picks]})


async def test_the_same_address_in_several_agents_is_one_app(site: Site, fakes: Fakes) -> None:
    fakes.add("notes", key=KEY)
    url = "http://fake/notes/mcp"
    machine = (await send(site, report(("claude-code", [http("notes", url)]), ("codex", [http("my-notes", url + "/", KEY)]))))["machine"]
    assert [e["entries"][0]["status"] for e in machine["agents"]] == ["new", "new"] and {a["state"] for a in machine["agents"]} == {"separate"}
    got = await add(site, machine["id"], ("claude-code", "notes"), ("codex", "my-notes"))
    assert len(got["added"]) == 1 and got["skipped"] == [] and got["added"][0]["has_key"]
    agents = (await site("GET", "/import"))["machines"][0]["agents"]
    assert [(a["entries"][0]["status"], a["entries"][0]["app"]) for a in agents] == [("plugged", got["added"][0]["slug"])] * 2
    again = await add(site, machine["id"], ("codex", "my-notes"), ("codex", "nothing"))
    assert again["added"] == [] and [s["why"] for s in again["skipped"]] == ["It is already plugged in as My notes.", "laptop didn't report it."]


async def test_keys_are_never_shown_and_forgotten_after_a_day(site: Site, fakes: Fakes, tmp_path: Path) -> None:
    fakes.add("notes", key=KEY)
    secret = "sk-ant-verysecretvalue0123456789"
    body = report(("gemini", [http("notes", "http://fake/notes/mcp", KEY), http("inurl", f"https://x.example.com/mcp?token={secret}"),
                              {"name": "files", "transport": "stdio", "command": "npx", "args": ["-y", "files-mcp", "--api-key", secret], "env": {"FILES_TOKEN": secret}}]))
    machine = (await send(site, body))["machine"]
    shown = json.dumps(machine) + json.dumps(await site("GET", "/import"))
    assert KEY not in shown and secret not in shown and [e["has_key"] for e in machine["agents"][0]["entries"]] == [True, False, True]
    assert machine["agents"][0]["entries"][1]["status"] == "unsupported"
    stored = b"".join(p.read_bytes() for p in (tmp_path / "data").iterdir() if p.is_file())
    assert KEY.encode() not in stored and secret.encode() not in stored
    site.clock.ahead += 25 * 3600
    got = await add(site, machine["id"], ("gemini", "notes"))
    assert got == {"added": [], "skipped": [{"name": "notes", "why": "Its key was forgotten after 24 hours. Run plugway scan there again."}]}
    assert site.core.db.val("SELECT secrets FROM machines") is None
    await site("DELETE", f"/import/{machine['id']}")
    assert (await site("GET", "/import"))["machines"] == []


async def test_loopback_and_the_servers_names_are_one_host(site: Site, fakes: Fakes) -> None:
    fakes.add("notes")
    await site("POST", "/apps", {"name": "Notes", "url": "http://127.0.0.1:8950/notes/mcp"})
    entries = [http(str(i), u) for i, u in enumerate((
        "http://127.0.0.1:8950/notes/mcp", "http://localhost:8950/notes/mcp/", "http://plugway:8950/notes/mcp", "http://laptop.local:8950/notes/mcp",
        "http://127.0.0.1:8951/notes/mcp", "http://127.0.0.1:8950/other/mcp", "http://elsewhere:8950/notes/mcp", "http://127.0.0.1:8640/mcp"))]
    machine = (await send(site, report(("claude-code", entries))))["machine"]
    assert [e["status"] for e in machine["agents"][0]["entries"]] == ["plugged"] * 4 + ["new"] * 3 + ["plugway"]
    assert machine["agents"][0]["state"] == "mixed"
    only = (await send(site, report(("codex", [http("plugway", "http://plugway:8640/mcp"), http("off", "http://elsewhere/mcp", disabled=True)]))))["machine"]
    assert only["id"] == machine["id"] and [a["state"] for a in only["agents"]] == ["plugged"]


async def test_an_address_on_the_other_computer_is_explained(site: Site, fakes: Fakes) -> None:
    fakes.add("gone").up = False
    machine = (await send(site, report(("claude-code", [http("gone", "http://127.0.0.1:7000/gone/mcp")]))))["machine"]
    got = await add(site, machine["id"], ("claude-code", "gone"))
    assert not got["added"] and "On laptop that address means laptop itself." in got["skipped"][0]["why"]
    assert not got["skipped"][0]["why"].startswith("Gone:")


async def test_only_a_person_plugs_in_and_only_known_agents_report(site: Site, fakes: Fakes) -> None:
    fakes.add("notes")
    machine = (await send(site, report(("claude-code", [http("notes", "http://fake/notes/mcp")]))))["machine"]
    full, plain = await site.agent("full"), await site.agent()
    pick = {"entries": [{"agent": "claude-code", "name": "notes"}]}
    await site("POST", f"/import/{machine['id']}/add", pick, want=403, token=full.token)
    await site("POST", "/import/report", report(), want=403, token=plain.token)
    await send(site, report(("emacs", [])), want=400)
    await send(site, report(name=" "), want=400)
