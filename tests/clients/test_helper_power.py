"""The real helper as a process, with fake `docker` and `systemctl` programs that write down what they were asked."""

import errno
import json
import os
import socket
import stat
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from cli_kit import OLD_PYTHON, PYTHONS, ROOT

from plugway.client import power

POWER = ROOT / "plugway" / "client" / "power.py"

FAKE = """#!/bin/sh
dir=$(dirname "$0")
echo "$(basename "$0") $* @$PWD" >> "$dir/calls"
name=$(basename "$PWD")
if [ "$(basename "$0")" = docker ]; then
  case "$2" in
    ps) cat "$PWD/ps.json" 2>/dev/null || true ;;
    up) sleep "$(cat "$dir/delay" 2>/dev/null || echo 0)"
        [ -f "$PWD/broken" ] && { echo "pulling" >&2; echo "no such image: texloft" >&2; exit 1; }
        echo "begin up $name" >> "$dir/order"; sleep 0.1; echo "end up $name" >> "$dir/order"
        echo '{"Service":"web","State":"running","Project":"'"$name"'"}' > "$PWD/ps.json" ;;
    stop) echo "begin stop $name" >> "$dir/order"; sleep 0.1; echo "end stop $name" >> "$dir/order"
        echo '{"Service":"web","State":"exited","ExitCode":137}' > "$PWD/ps.json" ;;
  esac
else
  case "$2" in
    is-active) if [ -f "$dir/$4.on" ]; then echo active; else echo inactive; exit 3; fi ;;
    start) : > "$dir/$4.on" ;;
    stop) rm -f "$dir/$4.on" ;;
    show) if [ "$7" = ghost.service ]; then echo not-found; else echo loaded; fi ;;
  esac
fi
"""


class Box:
    """A fake home with two compose projects, the fake programs and (when started) the helper."""

    def __init__(self, home, short_dir):
        self.home, self.dir, self.processes = home, short_dir / "power", []
        self.bin = short_dir / "bin"
        self.bin.mkdir()
        for name in ("docker", "systemctl"):
            (self.bin / name).write_text(FAKE)
            (self.bin / name).chmod(0o755)
        for name in ("texloft", "files"):
            folder = home / "apps" / name
            folder.mkdir(parents=True)
            (folder / "compose.yaml").write_text("services:\n  web:\n    image: x\n")
        self.env = {"HOME": str(home), "PATH": f"{self.bin}:/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"}

    def config(self, *units):
        path = self.home / ".config/plugway/power.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"units": list(units)}))

    def command(self, *args, python=sys.executable, code=0):
        done = subprocess.run([python, str(POWER), *args], env=self.env, capture_output=True, text=True, timeout=30)
        assert "Traceback" not in done.stderr, done.stderr
        assert done.returncode == code, done.stdout + done.stderr
        return done.stdout + done.stderr

    def serve(self, python=sys.executable, umask=None):
        process = subprocess.Popen([python, str(POWER), "serve", "--dir", str(self.dir)], env=self.env,
                                   stderr=subprocess.PIPE, text=True,
                                   preexec_fn=(lambda: os.umask(umask)) if umask is not None else None)
        self.processes.append(process)
        line = ""
        while "listening" not in line:
            line = process.stderr.readline()
            assert line, "the helper stopped: " + str(process.poll())
        return process

    def connect(self):
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(20)
        s.connect(str(self.dir / "power.sock"))
        return s

    def ask(self, **request):
        with self.connect() as s:
            s.sendall((json.dumps(request) + "\n").encode())
            return json.loads(s.makefile().readline())

    def calls(self):
        path = self.bin / "calls"
        return path.read_text().splitlines() if path.exists() else []


TEXLOFT = {"id": "compose:texloft", "name": "Texloft", "kind": "compose", "dir": "~/apps/texloft"}
FILES = {"id": "compose:files", "name": "Files", "kind": "compose", "dir": "~/apps/files"}
PRESS = {"id": "user:press", "name": "Press", "kind": "systemd-user", "unit": "press.service"}


@pytest.fixture
def box(fake_home, short_dir):
    b = Box(fake_home, short_dir)
    yield b
    for process in b.processes:
        if process.poll() is None:
            process.terminate()
            process.wait(10)
        process.stderr.close()


@pytest.mark.parametrize("python", PYTHONS, ids=["venv", "python39"])
def test_start_stop_status_list(box, python):
    box.config(TEXLOFT, PRESS)
    process = box.serve(python, umask=0)
    assert stat.S_IMODE((box.dir / "power.sock").stat().st_mode) == 0o600, "even under a loose umask"
    assert box.ask(op="list") == {"ok": True, "units": [
        {"id": "compose:texloft", "name": "Texloft", "kind": "compose", "state": "stopped"},
        {"id": "user:press", "name": "Press", "kind": "systemd-user", "state": "stopped"}]}
    for unit in ("compose:texloft", "user:press"):
        assert box.ask(op="start", unit=unit) == {"ok": True, "state": "running"}
        assert box.ask(op="status", unit=unit) == {"ok": True, "state": "running"}
        assert box.ask(op="stop", unit=unit) == {"ok": True, "state": "stopped"}
    folder = os.path.realpath(box.home / "apps/texloft")
    calls = box.calls()
    assert f"docker compose up -d --no-build --no-recreate @{folder}" in calls
    assert f"docker compose stop @{folder}" in calls
    assert any(c.startswith("systemctl --user start -- press.service @") for c in calls)
    process.terminate()
    assert process.wait(10) == 0
    assert not (box.dir / "power.sock").exists()
    log = process.stderr.read()
    assert len(log.splitlines()) == 4 and "start compose:texloft: running" in log


def test_hostile_lines(box):
    box.config(TEXLOFT)
    box.serve()
    bad = ["not json", "[1]", '"start"', "{}", '{"op":"rm"}', '{"op":["start"]}', '{"op":"start"}',
           '{"op":"start","unit":["compose:texloft"]}', '{"op":"start","unit":"compose:nope; rm -rf /"}',
           '{"op":"start","unit":"../../etc"}', "[" * 3000, '{"op":"stop","unit":"compose:texloft\\u0000"}']
    with box.connect() as s:
        reader = s.makefile("rb")
        for line in bad:  # one connection serves many lines
            s.sendall(line.encode() + b"\n")
            reply = json.loads(reader.readline())
            assert reply["ok"] is False and reply["error"], line
        s.sendall(b"\xff\xfe\n\n" + b'{"op":"list"}\n')
        assert json.loads(reader.readline())["ok"] is False
        assert json.loads(reader.readline())["ok"] is True
    assert not [c for c in box.calls() if " up " in c or " stop " in c]
    for flood in (b"x" * 100_000, b"x" * 5000 + b"\n"):
        with box.connect() as s:
            try:
                s.sendall(flood)
                reply = s.makefile("rb").readline()
            except OSError as e:  # it hung up on the flood; macOS sometimes calls that "not connected"
                assert e.errno in (errno.EPIPE, errno.ECONNRESET, errno.ENOTCONN), e
                reply = b""
            assert not reply or b"too long" in reply
    # Extra fields never reach a command.
    assert box.ask(op="start", unit="compose:texloft", args=["--evil"], dir="/")["ok"]
    assert not [c for c in box.calls() if "evil" in c]


def test_failures_are_told_and_time_outs_hold(box, monkeypatch):
    box.config(TEXLOFT, {"id": "compose:gone", "name": "Gone", "kind": "compose", "dir": "~/apps/gone"})
    box.serve()
    (box.home / "apps/texloft/broken").write_text("")
    assert box.ask(op="start", unit="compose:texloft") == {"ok": False, "error": "no such image: texloft"}
    gone = box.ask(op="status", unit="compose:gone")
    assert gone["state"] == "unknown" and "apps/gone" in gone["error"]
    assert not box.ask(op="start", unit="compose:gone")["ok"]
    code, _, error = power.run(["/bin/sh", "-c", "sleep 30 & sleep 30"], timeout=0.3)
    assert code == 124 and "longer than" in error


def test_one_unit_is_never_started_and_stopped_at_once(box):
    box.config(TEXLOFT, FILES)
    box.serve()
    requests = [("start", "compose:texloft"), ("stop", "compose:texloft")] * 3 + [("start", "compose:files")]
    with ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda r: box.ask(op=r[0], unit=r[1]), requests))
    assert all(r["ok"] for r in replies)
    order = [line.split() for line in (box.bin / "order").read_text().splitlines()]
    mine = [line[:2] for line in order if line[2] == "texloft"]
    assert [m[0] for m in mine] == ["begin", "end"] * 6
    assert all(a[1] == b[1] for a, b in zip(mine[::2], mine[1::2]))


def test_states(box):
    box.config(TEXLOFT)
    box.serve()
    ps = box.home / "apps/texloft/ps.json"
    web, done, dead = ({"State": "running"}, {"State": "exited", "ExitCode": 0}, {"State": "exited", "ExitCode": 1})
    for containers, expected in (([web, done], "running"), ([web, dead], "partial"), ([done, dead], "stopped"),
                                 ([], "stopped")):
        for text in (json.dumps(containers), "\n".join(map(json.dumps, containers))):
            ps.write_text(text)
            assert box.ask(op="status", unit="compose:texloft")["state"] == expected, text
    ps.write_text("surprise")
    assert box.ask(op="status", unit="compose:texloft")["state"] == "unknown"


def test_plugway_itself_is_never_touched(box):
    for name, text in (("plugway", "services: {}\n"), ("plugway/server", "name: x\n"), ("renamed", "name: plugway\n"),
                       ("images", "services:\n  api:\n    image: plugway-api\n")):
        folder = box.home / "apps" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "compose.yaml").write_text(text)
        assert "Plugway itself" in box.command("add", "compose", str(folder), code=1), name
    (box.home / "apps/link").symlink_to(box.home / "apps/plugway")
    assert "Plugway itself" in box.command("add", "compose", str(box.home / "apps/link"), code=1)
    for unit in ("plugway", "plugway-power.service", "plugway@1.service"):
        assert "Plugway itself" in box.command("add", "user", unit, code=1)
    # A hand-edited config doesn't get round it, and neither does a project that turns out to be Plugway.
    box.config(dict(TEXLOFT, dir="~/apps/plugway"), {"id": "user:x", "name": "X", "kind": "systemd-user",
                                                     "unit": "plugway.service"}, FILES)
    (box.home / "apps/files/ps.json").write_text('{"State":"running","Project":"plugway"}')
    box.serve()
    assert [u["id"] for u in box.ask(op="list")["units"]] == ["compose:files"]
    assert box.ask(op="stop", unit="compose:texloft")["ok"] is False
    assert "Plugway itself" in box.ask(op="stop", unit="compose:files")["error"]
    assert not [c for c in box.calls() if "compose stop" in c or "compose up" in c or " stop -- " in c]


@pytest.mark.parametrize("python", PYTHONS, ids=["venv", "python39"])
def test_add_list_check_remove(box, python):
    def command(*args, **kwargs):
        return box.command(*args, python=python, **kwargs)

    assert "No units yet" in command("list")
    assert "Added compose:texloft (Texloft)" in command("add", "compose", str(box.home / "apps/texloft"))
    assert "already listed" in command("add", "compose", str(box.home / "apps/texloft"), code=1)
    other = box.home / "more/texloft/server"
    other.mkdir(parents=True)
    (other / "docker-compose.yml").write_text("services: {}\n")
    assert "There is one in ~/more/texloft/server" in command("add", "compose", str(other.parent), code=1)
    assert "Added compose:texloft-2" in command("add", "compose", str(other), "--name", "Texloft two")
    assert "Added user:press (Press)" in command("add", "user", "press")
    assert "Added user:ghost" in command("add", "user", "ghost.service")
    assert "systemd name" in command("add", "user", "x;rm -rf.service", code=1)
    saved = json.loads((box.home / ".config/plugway/power.json").read_text())["units"]
    assert saved[0] == TEXLOFT and saved[2] == PRESS
    assert "~/apps/texloft" in command("list")
    out = command("check", code=1)
    assert "stopped" in out and "there is no unit ghost.service" in out
    command("remove", "user:ghost")
    assert "no unit user:ghost" in command("remove", "user:ghost", code=1)
    assert "3 units" in command("check")
    (box.home / ".config/plugway/power.json").write_text("{")
    assert "Can't read" in command("add", "user", "x", code=1)
    assert (box.home / ".config/plugway/power.json").read_text() == "{", "a broken file is never overwritten"


def test_bad_entries_are_named(box):
    box.config(TEXLOFT, TEXLOFT, {"id": "user:a", "name": "A", "kind": "compose"}, {"id": "bad id"}, 7,
               dict(FILES, dir="relative/path"), dict(PRESS, unit="--now.service"))
    out = box.command("check", code=1)
    for words in ("listed twice", "kind must be", "bad id", "must be an object", "full path", "systemd name"):
        assert words in out, words


def test_one_helper_per_socket_and_stale_sockets_go(box):
    box.config()
    first = box.serve()
    assert "already running" in box.command("serve", "--dir", str(box.dir), code=1)
    first.kill()
    first.wait(10)
    assert (box.dir / "power.sock").exists()
    box.serve(OLD_PYTHON)
    assert box.ask(op="list") == {"ok": True, "units": []}
    (box.dir / "plain").mkdir()
    (box.dir / "plain/power.sock").write_text("mine")
    assert "not a socket" in box.command("serve", "--dir", str(box.dir / "plain"), code=1)
    assert (box.dir / "plain/power.sock").read_text() == "mine"


def test_a_half_sent_line_does_not_hold_a_connection_for_ever(short_dir, monkeypatch):
    import threading

    monkeypatch.setattr(power, "LINE_S", 0.2)
    ours, theirs = socket.socketpair()
    slots = threading.BoundedSemaphore(1)
    slots.acquire()
    thread = threading.Thread(target=power.serve_connection, args=(theirs, slots), daemon=True)
    began = time.monotonic()
    thread.start()
    ours.sendall(b'{"op":')
    thread.join(5)
    assert not thread.is_alive() and time.monotonic() - began < 3
    ours.close()


def test_the_service_file():
    text = power.unit_text(Path("/srv/my folder/100%"), python="/usr/bin/python3", script="/opt/power.py")
    assert 'ExecStart="/usr/bin/python3" "/opt/power.py" "serve" "--dir" "/srv/my folder/100%%"' in text
    assert "WantedBy=default.target" in text
