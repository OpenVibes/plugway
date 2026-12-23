"""Odd but real files, damaged state, hostile text and a full disk, for the CLI, the tray and the power helper."""

import asyncio
import json
import os
import signal
import subprocess
import sys
import time

import pytest

from cli_kit import PYTHONS
from clients_standin import AGENT, FULL
from test_cli_connect import CLAUDE, put
from test_helper_power import FILES, TEXLOFT, box  # noqa: F401 (a fixture)
from test_stdio_tray import ECHO, Client, gone, program

from plugway import tray
from plugway.client import plugway as cli_module
from plugway.client import power


class FullDisk:
    """What sys.stderr is when the disk with its log is full."""

    def write(self, text):
        raise OSError(28, "No space left on device")

    def flush(self):
        pass


# ------------------------------------------------------------------ the CLI


@pytest.mark.parametrize("extra", [
    'command = "x"\nargs = 5', 'url = "http://x"\nenv_http_headers = 5', 'url = "http://x"\nenv_http_headers = {A = ["b"]}',
    'url = "http://x"\nbearer_token_env_var = ["b"]'])
def test_an_entry_with_the_wrong_types_stops_nothing(any_cli, standin, fake_home, extra):
    path = put(fake_home, ".codex/config.toml", f"[mcp_servers.odd]\n{extra}\n")
    before = path.read_text()
    any_cli("login", standin.url, "--key", FULL)
    assert "odd" in any_cli("scan", "--no-send")
    any_cli("connect", "codex", "--key", AGENT)
    assert path.read_text().startswith(before) and "[mcp_servers.plugway]" in path.read_text()
    any_cli("disconnect", "codex")
    assert path.read_text() == before


def test_one_bad_address_does_not_make_a_gemini_file_unreadable(cli, standin, fake_home):
    put(fake_home, ".gemini/settings.json", '{"mcpServers": {"odd": {"url": "http://["}}}')
    cli("login", standin.url, "--key", FULL)
    assert "can't read it" not in cli("scan", "--no-send")


@pytest.mark.parametrize("address", ["http://[", "[::1", "http://my-server:99999"])
def test_a_broken_server_address_is_one_sentence(any_cli, address):
    out = any_cli("login", address, "--key", FULL, code=1)
    assert len(out.strip().splitlines()) == 1


def test_names_cannot_drive_the_terminal(cli, standin, fake_home):
    put(fake_home, ".claude.json", '{"mcpServers": {"a\\u001b[2J\\u009b1m\\ud83d\\nplugway": {"command": "x"}}}')
    cli("login", standin.url, "--key", FULL)
    out = cli("scan", "--no-send")
    assert "\x1b" not in out and "\x9b" not in out and "\nplugway" not in out
    assert "a" in out


@pytest.mark.parametrize("damage", ["", "[]", "{}", '{"files": []}', '{"files": {"/x": {}}}', "{"])
def test_a_damaged_state_file_is_said_and_not_a_crash(cli, standin, fake_home, damage):
    path = put(fake_home, ".claude.json", CLAUDE)
    cli("login", standin.url, "--key", FULL)
    state = put(fake_home, ".config/plugway/state.json", damage)
    for command in (("connect", "claude-code", "--key", AGENT), ("disconnect", "claude-code")):
        out = cli(*command, code=None)
        assert "state.json" in out or damage == "{}", out
    if damage != "{}":
        assert path.read_text() == CLAUDE and state.read_text() == damage, "nothing is changed or lost"


@pytest.mark.skipif(os.getuid() == 0, reason="root writes everywhere")
def test_nothing_changes_when_the_undo_cannot_be_saved(cli, standin, fake_home):
    path = put(fake_home, ".claude.json", CLAUDE)
    cli("login", standin.url, "--key", FULL)
    own = fake_home / ".config/plugway"
    (own / "backups").mkdir()
    own.chmod(0o500)  # the copy can still be written, the state can't
    try:
        assert "nothing changed" in cli("connect", "claude-code", "--key", AGENT, code=1)
    finally:
        own.chmod(0o700)
    assert path.read_text() == CLAUDE


def test_a_crash_between_the_two_writes_can_still_be_undone(fake_home, monkeypatch):
    path = put(fake_home, ".claude.json", CLAUDE)
    f = cli_module.open_config("claude-code", path)
    text, removed, added, _, _ = cli_module.plan_connect(f, "http://127.0.0.1:1", AGENT, [], set(), False)
    real = cli_module.write_atomic

    def power_cut(target, data, mode=None):
        real(target, data, mode)
        if target == path:
            raise KeyboardInterrupt

    monkeypatch.setattr(cli_module, "write_atomic", power_cut)
    with pytest.raises(KeyboardInterrupt):
        cli_module.apply_connect(f, text, removed, added, cli_module.load_state())
    monkeypatch.undo()
    monkeypatch.setenv("HOME", str(fake_home))
    assert "plugway" in json.loads(path.read_text())["mcpServers"]
    assert cli_module.main(["disconnect", "claude-code"]) == 0
    assert path.read_text() == CLAUDE


# ------------------------------------------------------------------ the tray


async def test_a_tray_that_cannot_log_still_ends_its_servers(short_dir, monkeypatch):
    monkeypatch.setattr(tray, "GRACE_S", 0.4)
    monkeypatch.setattr(sys, "stderr", FullDisk())
    service, path = tray.Tray(limit=1), str(short_dir / "t.sock")
    listener = await asyncio.start_unix_server(service.handle, path=path)
    try:
        for _ in range(3):  # each needs the only place
            client = Client(path)
            assert await client.open(program("import os\nprint(os.getpid(), flush=True)\n" + ECHO)) == {"ok": True}
            pid = int(await client.raw())
            client.close()
            await gone([pid])
            async with asyncio.timeout(3):
                while service.running or service.connections:
                    await asyncio.sleep(0.02)
    finally:
        listener.close()
        await service.close()


async def test_a_command_name_cannot_forge_log_lines(short_dir, capsys, monkeypatch):
    monkeypatch.setattr(tray, "GRACE_S", 0.4)
    script = short_dir / "x\n00:00:00 forged"
    script.write_text("#!/bin/sh\ncat\n")
    script.chmod(0o755)
    service, path = tray.Tray(), str(short_dir / "t.sock")
    listener = await asyncio.start_unix_server(service.handle, path=path)
    client = Client(path)
    assert await client.open({"command": str(script)}) == {"ok": True}
    client.close()
    listener.close()
    await service.close()
    assert "\n00:00:00 forged" not in capsys.readouterr().err


# ------------------------------------------------------------------ the power helper


def test_a_helper_that_cannot_log_still_answers(box, monkeypatch):  # noqa: F811
    box.config(TEXLOFT)
    monkeypatch.setenv("PATH", box.env["PATH"])
    monkeypatch.setattr(sys, "stderr", FullDisk())
    assert power.answer(b'{"op":"start","unit":"compose:texloft"}') == {"ok": True, "state": "running"}
    (box.home / "apps/texloft/broken").touch()
    assert power.answer(b'{"op":"start","unit":"compose:texloft"}') == {"ok": False, "error": "no such image: texloft"}


def test_a_child_that_left_the_group_does_not_hold_the_helper(short_dir):
    note = short_dir / "pid"
    code = ("import os, sys, time\nif os.fork() == 0:\n    os.setsid()\n"
            f"    open({str(note)!r}, 'w').write(str(os.getpid()))\n    time.sleep(12)\n    os._exit(0)\ntime.sleep(12)\n")
    began = time.monotonic()
    try:
        assert power.run([sys.executable, "-c", code], timeout=0.7)[0] == 124
        assert time.monotonic() - began < 6
    finally:
        os.kill(int(note.read_text()), signal.SIGKILL)


def test_a_failed_write_leaves_power_json_and_no_litter(box, monkeypatch):  # noqa: F811
    box.config(TEXLOFT)
    path = power.config_path()
    before = path.read_text()
    monkeypatch.setattr(power.json, "dump", lambda data, f, **_: FullDisk().write(""))
    with pytest.raises(OSError):
        power.write_config({"units": [FILES]})
    assert path.read_text() == before and [p.name for p in path.parent.iterdir()] == ["power.json"]


@pytest.mark.parametrize("python", PYTHONS, ids=["venv", "python39"])
def test_the_helper_never_leaves_zombies(box, python):  # noqa: F811
    box.config(TEXLOFT)
    process = box.serve(python)
    for _ in range(3):
        box.ask(op="status", unit="compose:texloft")
    children = subprocess.run(["ps", "-o", "stat=,ppid=", "-A"], capture_output=True, text=True).stdout
    assert not [row for row in children.splitlines() if row.split()[1] == str(process.pid)]
