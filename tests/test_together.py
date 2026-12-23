"""The parts as they really are, together: the demo with its MCP servers, the CLI, the power helper and the tray."""

from __future__ import annotations

import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Iterator

import httpx
import pytest
import uvicorn

from fake_helper import until
from fake_mcp import FakeApp, Fakes, short_dir
from harness import API, Agent, Clock, Site, running
from plugway.app import create_app
from plugway.config import Settings
from plugway.demo import Quiet
from plugway.demo_host import SERVERS, Host
from plugway.demo_seed import EMAIL, PASSWORD, seed
from plugway.demo_seed import Clock as DemoClock
from plugway.tasks import Tasks
from power_site import MIN, quiet

ROOT = Path(__file__).resolve().parents[1]
ENV = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "PYTHONPATH": str(ROOT)}
RECIPES_KEY = "demo_recipes_0123456789abcdef"


def a_port() -> socket.socket:
    """Tests run side by side, so each takes the first port that is free."""
    for port in (*range(8644, 8648), 0):
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            s.listen(64)                    # without it a second bind to the same port could still work
            return s
        except OSError:
            s.close()
    raise RuntimeError("no free port")


class Demo(Site):
    """The demo in this event loop, so its clock can be moved."""

    keys: list[Any]
    host: Host
    url: str


@pytest.fixture
async def demo(tmp_path: Path) -> AsyncIterator[Demo]:
    for server in SERVERS.values():
        server._session_manager = None      # each can be run only once, and there is a demo per test
    tasks, clock, port, inner = Tasks(), DemoClock(), a_port(), a_port()
    host = Host(inner.getsockname()[1], starts_in=0.05)
    url = f"http://127.0.0.1:{port.getsockname()[1]}"
    with short_dir() as folder:
        helper = await host.helper(Path(folder) / "power.sock")
        settings = Settings(data=tmp_path / "data", bind="127.0.0.1", public_url=url, tray="inline", power=f"{folder}/power.sock", background=False)
        app = create_app(settings, clock=clock)
        servers = []

        async def serve(what: Any, sock: socket.socket) -> None:
            server = Quiet(uvicorn.Config(what, log_level="error", timeout_graceful_shutdown=1))
            task = tasks.spawn(server.serve(sockets=[sock]))
            servers.append((server, task))
            await until(lambda: server.started or task.done(), 10)

        await serve(host.app, inner)
        keys = await seed(app.state.core, host, clock)
        await serve(app, port)
        async with httpx.AsyncClient(base_url=url, timeout=30, trust_env=False) as http:
            d = Demo(app, http, Fakes(), clock)                 # type: ignore[arg-type]
            d.keys, d.host, d.url = keys, host, url
            d.token = (await d("POST", "/auth/login", {"email": EMAIL, "password": PASSWORD}, token="none"))["token"]
            http.cookies.clear()
            app.state.core.prefs.values["ask_wait_s"] = 0
            yield d
        for server, task in reversed(servers):
            server.should_exit = True
            await asyncio.wait({task}, timeout=5)
        helper.close()
        await tasks.close()


async def pass_time(demo: Demo, minutes: float) -> None:
    demo.clock.back -= minutes * MIN                            # type: ignore[attr-defined]
    demo.core.control.tick()
    await until(lambda: not demo.core.control.stopping)


def state(demo: Demo, slug: str) -> str:
    return demo.core.apps.get(slug)["state"]


async def wake_question(demo: Demo) -> int:
    return next(a["id"] for a in (await demo("GET", "/approvals?status=pending"))["approvals"] if a["kind"] == "wake")


async def test_the_demo_sleeps_wakes_asks_and_keeps_a_set_awake(demo: Demo) -> None:
    agent = Agent(demo, demo.keys[0][0], demo.keys[0][1])
    assert state(demo, "recipes") == "asleep" and "recipes" not in demo.host.on
    said = await agent.call("recipes.search_recipes", query="quick")
    assert not said.startswith(("FAILED", "NOT DONE")) and "recipes" in demo.host.on
    assert "woke Recipes in" in (await demo.last_call())["note"]
    await pass_time(demo, 3)                                    # its quiet minutes are 2 here
    assert state(demo, "recipes") == "asleep" and "recipes" not in demo.host.on

    assert (await agent.call("workbench.list_projects")).startswith("NOT DONE: Workbench is asleep. Access requested")
    await demo("POST", f"/approvals/{await wake_question(demo)}", {"decision": "deny"})
    assert (await agent.call("workbench.list_projects")).startswith("NOT DONE") and "workbench" not in demo.host.on
    await pass_time(demo, 90)                                   # the no is forgotten, and the agent asks again
    assert (await agent.call("workbench.list_projects")).startswith("NOT DONE: Workbench is asleep. Access requested")
    await demo("POST", f"/approvals/{await wake_question(demo)}", {"decision": "once"})
    await until(lambda: state(demo, "workbench") == "on")
    assert "birdhouse" in (await agent.call("workbench.list_projects")).lower()

    dinner = next(s for s in (await demo("GET", "/sets"))["sets"] if s["name"] == "Dinner")
    await demo("POST", f"/sets/{dinner['id']}/switch", {"on": True})
    await until(lambda: state(demo, "recipes") == state(demo, "ledger") == "on")
    await pass_time(demo, 20)
    assert state(demo, "recipes") == "on" and state(demo, "workbench") == "asleep"
    await demo("POST", f"/sets/{dinner['id']}/switch", {"on": False})
    await until(lambda: not demo.core.control.stopping)
    assert state(demo, "recipes") == "asleep" and state(demo, "chores") == "on"


async def test_the_cli_with_the_demo(demo: Demo, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    settings = home / ".claude.json"
    own = {"type": "stdio", "command": "npx", "args": ["-y", "something-else"]}
    before = json.dumps({"theme": "dark", "mcpServers": {
        "my-recipes": {"type": "http", "url": demo.host.url("recipes"), "headers": {"Authorization": f"Bearer {RECIPES_KEY}"}}, "other": own}}, indent=2)
    settings.write_text(before)

    async def cli(*args: str) -> str:
        done = await asyncio.to_thread(subprocess.run, [sys.executable, str(ROOT / "plugway/client/plugway.py"), *args],
                                       env={**ENV, "HOME": str(home)}, capture_output=True, text=True, timeout=30)
        assert done.returncode == 0, done.stdout + done.stderr
        assert RECIPES_KEY not in done.stdout + done.stderr
        return done.stdout

    async def reported() -> dict[str, Any]:
        await cli("scan")
        machine = max((await demo("GET", "/import"))["machines"], key=lambda m: m["seen_at"])
        return next(a for a in machine["agents"] if a["agent"] == "claude-code")

    await cli("login", demo.url, "--key", (await demo("POST", "/keys", {"name": "cli", "scope": "full"}))["token"])
    found = {e["name"]: (e["status"], e["app"]) for e in (await reported())["entries"]}
    assert found == {"my-recipes": ("plugged", "recipes"), "other": ("new", None)}

    await cli("connect", "claude-code", "--key", demo.keys[0][0])
    now = json.loads(settings.read_text())
    assert set(now["mcpServers"]) == {"plugway", "other"} and now["mcpServers"]["other"] == own and now["theme"] == "dark"
    entry = now["mcpServers"]["plugway"]
    r = await demo.http.post(entry["url"], headers=entry["headers"], json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert r.status_code == 200 and "find_tools" in r.text
    again = await reported()
    assert again["state"] == "mixed" and {e["name"]: e["status"] for e in again["entries"]} == {"plugway": "plugway", "other": "new"}
    await cli("disconnect", "claude-code")
    assert settings.read_text() == before

    await cli("wake", "recipes")
    await until(lambda: state(demo, "recipes") == "on")
    await cli("sleep", "recipes")
    assert state(demo, "recipes") == "asleep"
    assert "Dinner is on" in await cli("set", "dinner", "on")


async def test_the_demo_as_a_program() -> None:
    port = 8648                             # and the next one; a_port() leaves these two alone
    process = await asyncio.create_subprocess_exec(sys.executable, "-m", "plugway.cli", "demo", "--port", str(port),
                                                   env={**ENV, "PLUGWAY_DEMO_TICK": "0"}, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        async with asyncio.timeout(25):
            if b"demo" not in await process.stdout.readline():
                why = (await process.stderr.read()).decode()
                assert "is taken" in why, why
                pytest.skip("another program has the ports")
            async with httpx.AsyncClient(trust_env=False) as http:
                assert (await http.get(f"http://127.0.0.1:{port}{API}/health")).json()["app"] == "plugway"
            process.send_signal(signal.SIGTERM)
            assert await process.wait() == 0
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


# ---------------------------------------------------------------- the real power helper, with made-up docker and systemctl

PRETEND = """#!/bin/sh
me=$(basename "$0")
echo "$me $*" >> "$FAKE/calls"
case "$me $2" in
  *" ps") cat "$PWD/ps.json" 2>/dev/null || true ;;
  *" up") echo '{"Service":"web","State":"running"}' > "$PWD/ps.json" ;;
  docker*" stop") echo '{"Service":"web","State":"exited"}' > "$PWD/ps.json" ;;
  *" is-active") if [ -f "$FAKE/$4.on" ]; then echo active; else echo inactive; exit 3; fi ;;
  *" start") : > "$FAKE/$4.on" ;;
  *" stop") rm -f "$FAKE/$4.on" ;;
  *" show") echo loaded ;;
esac
"""


class Contained(FakeApp):
    """It answers while its made-up container, or its made-up systemd unit, runs."""

    runs: Any = staticmethod(lambda: True)

    @property
    def up(self) -> bool:
        return self.runs()

    @up.setter
    def up(self, _: bool) -> None:
        pass


@pytest.fixture
def power_helper(tmp_path: Path) -> Iterator[tuple[Path, Path, Path]]:
    """(its socket, the folder of the compose project, the folder of the made-up programs)"""
    home, fake, project = tmp_path / "home", tmp_path / "bin", tmp_path / "home/apps/texloft"
    fake.mkdir()
    project.mkdir(parents=True)
    (project / "compose.yaml").write_text("services:\n  web:\n    image: x\n")
    for name in ("docker", "systemctl"):
        (fake / name).write_text(PRETEND)
        (fake / name).chmod(0o755)
    config = home / ".config/plugway/power.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"units": [{"id": "compose:texloft", "name": "Texloft", "kind": "compose", "dir": "~/apps/texloft"},
                                            {"id": "user:press", "name": "Press", "kind": "systemd-user", "unit": "press.service"}]}))
    with short_dir() as folder:
        process = subprocess.Popen([sys.executable, str(ROOT / "plugway/client/power.py"), "serve", "--dir", f"{folder}/power"],
                                   env={**ENV, "HOME": str(home), "PATH": f"{fake}:/usr/bin:/bin", "FAKE": str(fake)}, stderr=subprocess.PIPE, text=True)
        assert process.stderr
        try:
            assert any("listening" in line for line in process.stderr)
            yield Path(folder) / "power/power.sock", project, fake
        finally:
            process.terminate()
            process.wait(10)
            process.stderr.close()


async def test_the_real_power_helper(tmp_path: Path, power_helper: tuple[Path, Path, Path], fakes: Fakes, clock: Clock) -> None:
    path, project, fake = power_helper
    container, unit = project / "ps.json", fake / "press.service.on"
    container.write_text('{"Service":"web","State":"running"}\n')
    unit.touch()
    async with running(tmp_path / "data", fakes, clock, power=str(path)) as site:
        await site.sign_up()
        tools = fakes.add("x").tools
        for name, power_unit, runs in (("texloft", "compose:texloft", lambda: "running" in container.read_text()), ("press", "user:press", unit.exists)):
            app = fakes.apps[name] = Contained(name, tools)
            app.runs = runs
            assert (await site.plug(app, unit=power_unit))["state"] == "on"
        units = (await site("GET", "/power/units"))["units"]
        assert units == [{"id": "compose:texloft", "name": "Texloft", "kind": "compose", "state": "running", "app": "texloft"},
                         {"id": "user:press", "name": "Press", "kind": "systemd-user", "state": "running", "app": "press"}]
        await quiet(site)
        assert {a["slug"]: a["state"] for a in site.core.apps.all()} == {"texloft": "asleep", "press": "asleep"}
        assert "exited" in container.read_text() and not unit.exists()
        agent = await site.agent()
        for name in ("texloft", "press"):
            assert (await agent.call(f"{name}.search_notes", query="x")).startswith("search_notes ran")
        ran = (fake / "calls").read_text()
        assert "compose up -d --no-build --no-recreate" in ran and "compose stop" in ran and "systemctl --user start" in ran
        container.write_text('{"Service":"web","State":"exited"}\n')
        await site.core.control.look()
        assert site.core.apps.get("texloft")["state"] == "asleep" and site.core.apps.get("press")["state"] == "on"


# ---------------------------------------------------------------- the real tray


@asynccontextmanager
async def a_tray(folder: str) -> AsyncIterator[str]:
    path = f"{folder}/tray/tray.sock"
    process = await asyncio.create_subprocess_exec(sys.executable, "-m", "plugway.tray", "serve", "--socket", path, env={**ENV, "HOME": folder},
                                                   stderr=subprocess.PIPE)
    try:
        assert process.stderr and b"listening" in await process.stderr.readline()
        yield path
    finally:
        process.terminate()
        await process.wait()


def runs(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


async def test_the_real_tray(tmp_path: Path, fakes: Fakes, clock: Clock) -> None:
    command = {"transport": "stdio", "command": sys.executable, "args": [str(Path(__file__).with_name("fake_stdio.py"))]}
    with short_dir() as folder:
        async with a_tray(folder) as path, running(tmp_path / "data", fakes, clock, tray=path) as site:
            await site.sign_up()
            app = (await site("POST", "/apps", {"name": "Pipes", **command, "env": {"PIPES_TOKEN": "t0ken-for-pipes"}}))["app"]
            assert (app["mode"], app["power"]["kind"], app["power"]["can"]) == ("on_demand", "stdio", True)
            assert (await site("GET", "/settings"))["tray"] == {"connected": True, "error": None}
            agent = await site.agent()
            first = int((await agent.call("pipes.pid")).split()[0])
            assert runs(first)
            await quiet(site)
            assert site.core.apps.get("pipes")["state"] == "asleep"
            await until(lambda: not runs(first))
            said = {int(s.split()[0]) for s in await asyncio.gather(*(agent.call("pipes.pid") for _ in range(10)))}
            assert len(said) == 1 and first not in said
