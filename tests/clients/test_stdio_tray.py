"""The tray with tiny Python programs standing in for stdio MCP servers."""

import asyncio
import json
import os
import signal
import subprocess
import sys
import time

import pytest

from cli_kit import PYTHONS, ROOT

from plugway import tray

ECHO = "import sys\nfor line in sys.stdin:\n    print(line, end='', flush=True)\n"
# Starts a child of its own that ignores SIGTERM, says both process ids, then echoes.
FAMILY = """
import os, subprocess, sys
child = subprocess.Popen([sys.executable, "-c",
    "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print(flush=True); time.sleep(60)"],
    stdout=subprocess.PIPE)
child.stdout.readline()
print(os.getpid(), child.pid, flush=True)
sys.stdin.read()
"""


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith("Z")


async def gone(pids, seconds=8):
    end = time.monotonic() + seconds
    while any(alive(p) for p in pids):
        assert time.monotonic() < end, f"still running: {[p for p in pids if alive(p)]}"
        await asyncio.sleep(0.05)


def program(code, python=sys.executable, **env):
    return {"command": python, "args": ["-c", code], "env": env}


class Client:
    def __init__(self, path):
        self.path = path

    async def open(self, request):
        self.reader, self.writer = await asyncio.open_unix_connection(self.path, limit=tray.LINE_LIMIT)
        await self.send(request if isinstance(request, bytes) else json.dumps(request).encode() + b"\n")
        return await self.line()

    async def send(self, data):
        self.writer.write(data)
        await self.writer.drain()

    async def line(self):
        return json.loads(await asyncio.wait_for(self.reader.readline(), 15))

    async def raw(self):
        return await asyncio.wait_for(self.reader.readline(), 15)

    def close(self):
        self.writer.close()


@pytest.fixture
async def running(short_dir, monkeypatch):
    """A tray in this event loop, with short patience so the tests are quick."""
    monkeypatch.setattr(tray, "GRACE_S", 0.4)
    path = str(short_dir / "tray.sock")
    service = tray.Tray()
    listener = await asyncio.start_unix_server(service.handle, path=path, limit=tray.LINE_LIMIT)
    service.path = path
    yield service
    listener.close()
    await service.close()


async def test_lines_pass_both_ways(running):
    client = Client(running.path)
    assert await client.open(program(ECHO)) == {"ok": True}
    for n in range(50):
        await client.send(json.dumps({"id": n}).encode() + b"\n")
    assert [(await client.line())["id"] for _ in range(50)] == list(range(50))
    big = b'{"x":"' + b"y" * (5 * 1024 * 1024) + b'"}\n'
    await client.send(big)
    assert await client.raw() == big
    client.close()


async def test_the_environment_is_clean(running, monkeypatch):
    monkeypatch.setenv("PLUGWAY_DATA", "/data")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "nope")
    client = Client(running.path)
    await client.open(program("import json, os; print(json.dumps(dict(os.environ)))", API_TOKEN="t1"))
    seen = await client.line()
    assert seen["API_TOKEN"] == "t1" and seen["PATH"] == os.environ["PATH"]
    assert set(seen) <= {"PATH", "HOME", "LANG", "TMPDIR", "API_TOKEN", "LC_CTYPE", "__CF_USER_TEXT_ENCODING"}


async def test_a_server_that_ends_says_why(running):
    client = Client(running.path)
    await client.open(program("import sys; print('{}'); sys.stderr.write('x' * 5000 + ' boom'); sys.exit(3)"))
    assert await client.line() == {}
    end = await client.line()
    assert end["tray"] == "exit" and end["code"] == 3
    assert len(end["stderr"]) == 2000 and end["stderr"].endswith(" boom")
    assert await client.raw() == b""


async def test_what_cannot_start_is_said(running):
    for request, words in (({"command": "no-such-program-here"}, "isn't installed"),
                           ({"command": "/etc/hosts"}, "Couldn't start"), ({"command": ""}, "no command"),
                           ({"command": "cat", "args": "x"}, "list of strings"),
                           ({"command": "cat", "env": {"A": 1}}, "must be strings"),
                           (b"nonsense\n", "one line"), (b"[1]\n", "one line")):
        client = Client(running.path)
        answer = await client.open(request)
        assert answer["ok"] is False and words in answer["error"], request
        assert await client.raw() == b""
    assert running.running == 0


async def test_closing_ends_the_server_and_its_children(running):
    client = Client(running.path)
    await client.open(program(FAMILY))
    pids = [int(p) for p in (await client.raw()).split()]
    assert all(alive(p) for p in pids)
    client.close()
    await gone(pids)
    assert running.running == 0


async def test_children_left_behind_do_not_keep_it_open(running):
    code = """
import subprocess, sys
child = subprocess.Popen(["sleep", "60"])  # inherits stdout
print(child.pid, flush=True)
"""
    client = Client(running.path)
    await client.open(program(code))
    pid = int(await client.raw())
    assert (await client.line())["code"] == 0
    await gone([pid])


async def test_a_slow_reader_still_gets_every_line(running):
    code = "for n in range(120): print(str(n) + ' ' + 'z' * 200000)"
    client = Client(running.path)
    await client.open(program(code))
    await asyncio.sleep(0.8)  # nobody reads: the server must wait, not the tray's memory grow without end
    seen = [int((await client.raw()).split()[0]) for _ in range(120)]
    assert seen == list(range(120))
    assert (await client.line())["code"] == 0


async def test_the_last_words_after_a_long_silence_arrive(running, monkeypatch):
    monkeypatch.setattr(tray, "QUIET_S", 0.2)
    code = "import time; time.sleep(0.6)\nfor n in range(40): print(str(n) + ' ' + 'z' * 200000)"
    client = Client(running.path)
    await client.open(program(code))
    assert [int((await client.raw()).split()[0]) for _ in range(40)] == list(range(40))
    assert (await client.line())["code"] == 0


async def test_a_server_that_stops_reading_is_ended(running, monkeypatch):
    monkeypatch.setattr(tray, "STUCK_S", 0.5)
    client = Client(running.path)
    await client.open(program("import time; time.sleep(60)"))
    client.writer.write(b"a" * (4 * 1024 * 1024) + b"\n")
    end = await client.line()
    assert end["tray"] == "exit" and "stopped reading" in end["stderr"]


async def test_a_server_that_closed_its_input_keeps_talking(running):
    code = """
import os, time
os.close(0)
print('{}', flush=True)
time.sleep(1)
print('{"n":1}', flush=True)
"""
    client = Client(running.path)
    await client.open(program(code))
    assert await client.line() == {}
    for _ in range(20):
        await client.send(b"{}\n")
    assert await client.line() == {"n": 1}
    assert (await client.line())["code"] == 0


async def test_lines_over_the_limit(short_dir, monkeypatch):
    monkeypatch.setattr(tray, "GRACE_S", 0.4)
    service = tray.Tray(line_limit=1000)
    path = str(short_dir / "t.sock")
    listener = await asyncio.start_unix_server(service.handle, path=path, limit=1000)
    client = Client(path)
    await client.open(program("print('y' * 5000, flush=True); import time; time.sleep(30)"))
    end = await client.line()
    assert end["tray"] == "exit" and "longer than the line limit" in end["stderr"]
    client = Client(path)
    await client.open(program(ECHO))
    await client.send(b"q" * 5000 + b"\n")
    assert "longer than the line limit" in (await client.line())["stderr"]
    listener.close()
    await service.close()


async def test_there_is_a_limit_on_servers(running):
    running.limit = 2
    first, second, third = Client(running.path), Client(running.path), Client(running.path)
    assert (await first.open(program(ECHO)))["ok"] and (await second.open(program(ECHO)))["ok"]
    assert "already runs 2 servers" in (await third.open(program(ECHO)))["error"]
    first.close()
    while running.running > 1:
        await asyncio.sleep(0.05)
    assert (await Client(running.path).open(program(ECHO)))["ok"]


async def test_spawn_for_inline_mode(monkeypatch):
    monkeypatch.setattr(tray, "GRACE_S", 0.4)
    server = await tray.spawn(sys.executable, ["-c", FAMILY])
    pids = [int(p) for p in (await server.stdout.readline()).split()]
    assert server.returncode is None
    began = time.monotonic()
    await asyncio.gather(server.stop(), server.stop())
    assert server.returncode is not None and time.monotonic() - began < 4
    await gone(pids, 2)
    stubborn = await tray.spawn(sys.executable, ["-c", "import signal,time\nsignal.signal(signal.SIGTERM, "
                                                 "signal.SIG_IGN)\nprint(flush=True)\ntime.sleep(60)"])
    await stubborn.stdout.readline()
    await stubborn.stop()
    assert stubborn.returncode == -signal.SIGKILL
    with pytest.raises(tray.SpawnError):
        await tray.spawn("no-such-program-here")


# Says its process id, then ignores being asked to stop.
STUBBORN = """
import os, signal, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
print(os.getpid(), flush=True)
time.sleep(60)
"""


@pytest.mark.parametrize("python", PYTHONS, ids=["venv", "python39"])
async def test_the_tray_program_leaves_no_orphans_when_it_stops(python, short_dir, fake_home):
    path = str(short_dir / "sock" / "tray.sock")
    env = {"HOME": str(fake_home), "PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"}
    process = subprocess.Popen([python, "-m", "plugway.tray", "serve", "--socket", path], env=env, cwd=str(short_dir),
                               stderr=subprocess.PIPE, text=True)
    try:
        assert "listening" in await asyncio.to_thread(process.stderr.readline)
        assert os.stat(path).st_mode & 0o777 == 0o600
        second = subprocess.run([python, "-m", "plugway.tray", "serve", "--socket", path], env=env,
                                capture_output=True, text=True, timeout=10, cwd=str(short_dir))
        assert second.returncode == 1 and "already listening" in second.stderr
        client = Client(path)
        assert "isn't installed" in (await client.open({"command": "no-such-program-here"}))["error"]
        client = Client(path)
        await client.open(program("import os; print(input() + os.environ['API_TOKEN'])", python, API_TOKEN="t1"))
        await client.send(b"token=\n")
        assert await client.raw() == b"token=t1\n"
        assert await client.line() == {"tray": "exit", "code": 0, "stderr": ""}
        client = Client(path)
        assert await client.open({"command": python, "args": ["-c", FAMILY], "env": {}}) == {"ok": True}
        pids = [int(p) for p in (await client.raw()).split()]
        process.send_signal(signal.SIGTERM)
        await gone(pids)
        assert await asyncio.to_thread(process.wait, 10) == 0
        assert not os.path.exists(path)
    finally:
        if process.poll() is None:
            process.kill()
        process.stderr.close()


@pytest.mark.parametrize("python", PYTHONS, ids=["venv", "python39"])
async def test_stopping_the_tray_right_after_a_hang_up(python, short_dir, fake_home):
    path = str(short_dir / "tray.sock")
    env = {"HOME": str(fake_home), "PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"}
    process = subprocess.Popen([python, "-m", "plugway.tray", "serve", "--socket", path], env=env, cwd=str(short_dir),
                               stderr=subprocess.PIPE, text=True)
    try:
        assert "listening" in await asyncio.to_thread(process.stderr.readline)
        client = Client(path)
        await client.open({"command": python, "args": ["-c", STUBBORN], "env": {}})
        pid = int(await client.raw())
        client.close()
        await asyncio.sleep(0.3)  # the server is now inside its grace time
        process.send_signal(signal.SIGTERM)
        assert await asyncio.to_thread(process.wait, 10) == 0
        await gone([pid], 2)
    finally:
        if process.poll() is None:
            process.kill()
        process.stderr.close()
        if "pid" in locals() and alive(pid):
            os.kill(pid, signal.SIGKILL)
