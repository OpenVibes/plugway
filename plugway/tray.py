"""The stdio tray: runs stdio MCP servers and passes their lines through a unix socket (CONTRACT §9).

    python -m plugway.tray serve --socket /tray/tray.sock [--max 32]

One connection is one server. The first line in is {"command", "args", "env"}; the reply is {"ok":true} or
{"ok":false,"error"}; then stdin and stdout pass through line by line. Closing the connection ends the server and
its children; a server that ends by itself is followed by {"tray":"exit","code","stderr"}. Standard library only.

The same code runs `inline` servers inside another asyncio program:

    server = await spawn(command, args, env)   # SpawnError carries a sentence for the person
    server.stdin.write(line); await server.stdin.drain()
    line = await server.stdout.readline()      # b"" once it has ended; lines up to 32 MB
    server.returncode, server.stderr_tail()
    await server.stop()                        # SIGTERM to the process group, SIGKILL after 3 s; always call it

A server only sees PATH, HOME, LANG and TMPDIR from this program, plus the `env` it is given.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import socket
import stat
import sys
import time

LINE_LIMIT = 32 * 1024 * 1024
BASE_ENV = ("PATH", "HOME", "LANG", "TMPDIR")
STDERR_CHARS = 2000
GRACE_S = 3.0
HELLO_S = 10.0
STUCK_S = 120.0  # a server that reads nothing for this long is hung
QUIET_S = 2.0
MAX_SERVERS = 32


class SpawnError(Exception):
    pass


def log(message):
    line = "".join(c if c.isprintable() else "?" for c in message)
    try:
        print(time.strftime("%H:%M:%S ") + line, file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass  # a full disk must not keep a server from being ended


class Server:
    """A running stdio server and everything it started (one process group)."""

    def __init__(self, process):
        self.process = process
        self.stdin, self.stdout = process.stdin, process.stdout
        self._tail = bytearray()
        self._errors = asyncio.ensure_future(self._collect())
        self._stopping = None

    async def _collect(self):
        while True:
            chunk = await self.process.stderr.read(4096)
            if not chunk:
                return
            self._tail += chunk
            del self._tail[:-4 * STDERR_CHARS]

    def stderr_tail(self):
        return self._tail.decode("utf-8", "replace")[-STDERR_CHARS:]

    @property
    def returncode(self):
        return self.process.returncode

    async def wait(self):
        """Until the server itself has exited. (Process.wait also waits for pipes its children may hold.)"""
        while self.process.returncode is None:
            await asyncio.sleep(0.05)
        return self.process.returncode

    def _signal(self, number):
        try:
            os.killpg(self.process.pid, number)  # it leads its own group
            return True
        except (ProcessLookupError, PermissionError):
            return False

    async def stop(self):
        if self._stopping is None:
            self._stopping = asyncio.ensure_future(self._stop())
        await asyncio.shield(self._stopping)

    async def _stop(self):
        self._signal(signal.SIGTERM)
        deadline = time.monotonic() + GRACE_S
        while self._signal(0) and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        self._signal(signal.SIGKILL)
        await self.wait()
        await asyncio.wait({self._errors}, timeout=1)
        self._errors.cancel()


async def spawn(command, args=(), env=None, limit=LINE_LIMIT):
    env = {} if env is None else env
    if not isinstance(command, str) or not command:
        raise SpawnError("There is no command to run.")
    if not isinstance(args, (list, tuple)) or not all(isinstance(a, str) for a in args):
        raise SpawnError("The arguments must be a list of strings.")
    if not isinstance(env, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in env.items()):
        raise SpawnError("The environment variables must be strings.")
    full = {k: os.environ[k] for k in BASE_ENV if k in os.environ}
    full.update(env)
    folder = full.get("HOME", "")
    try:
        process = await asyncio.create_subprocess_exec(
            command, *args, env=full, cwd=folder if os.path.isdir(folder) else None, limit=limit,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            start_new_session=True)
    except FileNotFoundError:
        raise SpawnError(f"{command} isn't installed here.") from None
    except (OSError, ValueError) as e:
        raise SpawnError(f"Couldn't start {command}: {getattr(e, 'strerror', None) or e}") from None
    return Server(process)


class Relay:
    """Passes lines between one connection and one server until either side ends."""

    def __init__(self, reader, writer, server):
        self.reader, self.writer, self.server = reader, writer, server
        self.blocked, self.last_line, self.problem = False, time.monotonic(), ""

    async def inbound(self):
        """Returns "closed" when the other side hangs up, "server" when the server must be ended."""
        deaf = False
        while True:
            try:
                line = await self.reader.readline()
            except ValueError:
                self.problem = "A request was longer than the line limit."
                return "server"
            except OSError:
                return "closed"
            if not line.endswith(b"\n"):
                return "closed"
            if deaf:
                continue
            try:
                self.server.stdin.write(line)
                await asyncio.wait_for(self.server.stdin.drain(), STUCK_S)
            except asyncio.TimeoutError:  # before OSError, which it is a kind of from Python 3.11
                self.problem = "It stopped reading its input."
                return "server"
            except OSError:
                deaf = True  # it closed its input; keep reading so a hang-up is still noticed

    async def outbound(self):
        while True:
            try:
                line = await self.server.stdout.readline()
            except ValueError:
                self.problem = "An answer was longer than the line limit."
                return "server"
            if not line:
                return "server"
            try:
                self.writer.write(line if line.endswith(b"\n") else line + b"\n")
                self.blocked = True
                await self.writer.drain()
            except OSError:
                return "closed"
            self.blocked, self.last_line = False, time.monotonic()

    async def run(self):
        inbound, outbound = asyncio.ensure_future(self.inbound()), asyncio.ensure_future(self.outbound())
        exited = asyncio.ensure_future(self.server.wait())
        try:
            done, _ = await asyncio.wait({inbound, outbound, exited}, return_when=asyncio.FIRST_COMPLETED)
            if any(task is not exited and task.result() == "closed" for task in done):
                return
            await self.server.stop()  # also ends children that still hold its output open
            self.last_line = time.monotonic()  # the quiet time starts now, however long it was idle before
            while not outbound.done() and not (inbound.done() and inbound.result() == "closed"):
                if not self.blocked and time.monotonic() - self.last_line > QUIET_S:
                    break  # something that left the process group still holds the pipe
                await asyncio.wait({t for t in (inbound, outbound) if not t.done()}, timeout=0.2,
                                   return_when=asyncio.FIRST_COMPLETED)
            outbound.cancel()
            tail = self.server.stderr_tail()
            if self.problem:
                tail = (tail + "\n" + self.problem).strip()[-STDERR_CHARS:]
            await send(self.writer, {"tray": "exit", "code": self.server.returncode, "stderr": tail})
        finally:
            for task in (inbound, outbound, exited):
                task.cancel()
            await asyncio.gather(inbound, outbound, exited, return_exceptions=True)


async def send(writer, message):
    try:
        writer.write((json.dumps(message) + "\n").encode())
        await asyncio.wait_for(writer.drain(), HELLO_S)
    except (OSError, asyncio.TimeoutError):
        pass


class Tray:
    def __init__(self, limit=MAX_SERVERS, line_limit=LINE_LIMIT):
        self.limit, self.line_limit = limit, line_limit
        self.running = 0
        self.connections = set()
        self.servers = set()  # until each one's whole group is gone

    async def handle(self, reader, writer):
        task = asyncio.current_task()
        self.connections.add(task)
        server, counted = None, False
        try:
            try:
                first = await asyncio.wait_for(reader.readline(), HELLO_S)
                if not first:
                    return
                request = json.loads(first)
                if not isinstance(request, dict):
                    raise ValueError
                if self.running >= self.limit:
                    raise SpawnError(f"The tray already runs {self.limit} servers. Unplug one, or raise --max.")
                self.running, counted = self.running + 1, True
                server = await spawn(request.get("command"), request.get("args") or [], request.get("env") or {},
                                     self.line_limit)
                self.servers.add(server)
            except SpawnError as e:
                await send(writer, {"ok": False, "error": str(e)})
                return
            except (ValueError, RecursionError, asyncio.TimeoutError):
                await send(writer, {"ok": False, "error": 'Send {"command", "args", "env"} on one line first.'})
                return
            name = os.path.basename(request["command"])  # arguments and env may hold secrets: never logged
            log(f"started {name} (pid {server.process.pid})")
            await send(writer, {"ok": True})
            await Relay(reader, writer, server).run()
        except asyncio.CancelledError:
            pass  # the tray is stopping
        except OSError:
            pass
        finally:
            if server:
                await server.stop()
                self.servers.discard(server)
                log(f"ended pid {server.process.pid} (code {server.returncode})")
            if counted:
                self.running -= 1
            writer.close()
            self.connections.discard(task)

    async def close(self):
        for task in list(self.connections):
            task.cancel()
        # A cancelled connection may have been stopping its server: see every one through to SIGKILL.
        if self.connections:
            await asyncio.wait(list(self.connections), timeout=GRACE_S + 3)
        await asyncio.gather(*(server.stop() for server in list(self.servers)))


def clear_stale(path):
    if not os.path.lexists(path):
        return
    if not stat.S_ISSOCK(os.lstat(path).st_mode):
        raise SystemExit(f"{path} is there and is not a socket.")
    probe = socket.socket(socket.AF_UNIX)
    probe.settimeout(2)
    try:
        probe.connect(path)
    except ConnectionRefusedError:
        os.unlink(path)
    except OSError as e:
        raise SystemExit(f"Can't check {path}: {e.strerror or e}") from None
    else:
        raise SystemExit("A tray is already listening there.")
    finally:
        probe.close()


async def serve(path, max_servers=MAX_SERVERS):
    os.makedirs(os.path.dirname(path) or ".", mode=0o700, exist_ok=True)
    clear_stale(path)
    tray = Tray(max_servers)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        loop.add_signal_handler(number, stop.set)
    old = os.umask(0o177)
    try:
        listener = await asyncio.start_unix_server(tray.handle, path=path, limit=LINE_LIMIT)
    except OSError as e:
        raise SystemExit(f"Can't listen on {path}: {e.strerror or e}") from None
    finally:
        os.umask(old)
    os.chmod(path, 0o600)
    log(f"listening on {path}")
    try:
        await stop.wait()
    finally:
        listener.close()
        await tray.close()
        if os.path.exists(path):
            os.unlink(path)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m plugway.tray", description="Runs stdio MCP servers.")
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--socket", default=os.environ.get("PLUGWAY_TRAY") or "/tray/tray.sock")
    s.add_argument("--max", type=int, default=MAX_SERVERS, help="servers at once")
    a = parser.parse_args(argv)
    asyncio.run(serve(a.socket, a.max))


if __name__ == "__main__":
    main()
