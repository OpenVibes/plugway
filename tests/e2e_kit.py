"""What the browser tests need around the web app: servers of their own on free ports, an agent, and a page that reports its errors."""

from __future__ import annotations

import os
import random
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import uvicorn

from fake_mcp import FakeApp, Fakes

ROOT = Path(__file__).resolve().parents[1]
DEMO_EMAIL, DEMO_PASSWORD = "demo@example.com", "demo-password-1"


def free_ports() -> int:
    """A free port whose next one is free too. Below the range systems hand out themselves, so nothing takes it in the meantime."""
    while True:
        port = random.SystemRandom().randrange(20000, 32000)
        with socket.socket() as a, socket.socket() as b:
            try:
                a.bind(("127.0.0.1", port))
                b.bind(("127.0.0.1", port + 1))
                return port
            except OSError:
                continue


@contextmanager
def plugway(*args: str, home: Path, **env: str) -> Iterator[subprocess.Popen]:
    process = subprocess.Popen([sys.executable, "-m", "plugway.cli", *args], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               env={"PATH": os.environ["PATH"], "HOME": str(home), "PYTHONUNBUFFERED": "1", **env})
    try:
        yield process
    finally:
        process.terminate()
        process.communicate(timeout=15)


def wait_for(url: str, process: subprocess.Popen) -> None:
    for _ in range(200):
        if process.poll() is not None:
            raise RuntimeError(f"The server ended: {process.stdout.read()}")
        try:
            httpx.get(url + "/api/v1/health")
            return
        except httpx.HTTPError:
            time.sleep(0.05)
    raise RuntimeError(f"Nothing answers at {url}")


@contextmanager
def app_on_a_port(app: FakeApp) -> Iterator[str]:
    """One fake app behind a real address, as an app on the same server would be."""
    fakes = Fakes()
    fakes.apps[app.name] = app
    server = uvicorn.Server(uvicorn.Config(fakes, host="127.0.0.1", port=0, log_level="critical", lifespan="off", timeout_graceful_shutdown=0))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}/{app.name}/mcp"
    server.should_exit = True
    thread.join(5)


class Agent:
    """A coding agent with a key, talking to /mcp."""

    def __init__(self, base: str, key: str, name: str = "claude-code") -> None:
        self.http = httpx.Client(base_url=base, timeout=60, headers={"Authorization": f"Bearer {key}"})
        self.pool = ThreadPoolExecutor(1)
        self.n = 0
        self.start = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": name, "version": "2.1"}})["result"]

    def rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self.n += 1
        r = self.http.post("/mcp", json={"jsonrpc": "2.0", "id": self.n, "method": method, "params": params})
        if session := r.headers.get("mcp-session-id"):
            self.http.headers["Mcp-Session-Id"] = session
        assert r.status_code == 200, f"{r.status_code} {r.text}"
        return r.json()

    def do(self, name: str, **args: Any) -> str:
        return "\n".join(c.get("text", "") for c in self.rpc("tools/call", {"name": name, "arguments": args})["result"]["content"])

    def call(self, ref: str, reason: str = "", **args: Any) -> str:
        return self.do("call", tool=ref, arguments=args, reason=reason)

    def begin(self, ref: str, reason: str = "", **args: Any) -> Future[str]:
        """A call that goes on while the person does something."""
        return self.pool.submit(self.call, ref, reason, **args)

    def close(self) -> None:
        self.pool.shutdown()
        self.http.close()


def open_page(chrome: Any, problems: list[str], state: Any = None) -> Any:
    """A page of a new visitor. What goes wrong on it lands in `problems`; refusals the test provokes are not page errors."""
    page = chrome.new_context(viewport={"width": 1280, "height": 1000}, storage_state=state, color_scheme="dark").new_page()
    page.set_default_timeout(8000)
    page.on("pageerror", lambda e: problems.append(f"{page.url}: {e}"))
    page.on("console", lambda m: m.type in ("error", "warning") and "Failed to load resource" not in m.text and problems.append(f"{page.url}: {m.text}"))
    return page
