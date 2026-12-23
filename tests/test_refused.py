"""Refused requests over a real socket: each one gets its status and its sentence, also when it carried a body."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, AsyncIterator

import httpx
import pytest
import uvicorn

from harness import API, Clock, Fakes, Site, running
from plugway import guard
from plugway.demo import Quiet


@pytest.fixture
async def base(tmp_path: Path, fakes: Fakes, clock: Clock) -> AsyncIterator[tuple[Site, str]]:
    async with running(tmp_path / "data", fakes, clock) as site:
        await site.sign_up()
        server = Quiet(uvicorn.Config(site.app, host="127.0.0.1", port=0, log_level="error", lifespan="off", timeout_graceful_shutdown=1))
        task = asyncio.create_task(server.serve())
        while not server.started:
            await asyncio.sleep(0.01)
        yield site, f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
        server.should_exit = True
        await task


async def test_two_hundred_refused_posts_are_all_answered(base: tuple[Site, str]) -> None:
    site, url = base
    agent, reader, gone = await site.agent(), await site.agent("read"), await site.agent()
    await site("DELETE", f"/keys/{gone.key['id']}")
    cases = [(f"{API}/approvals/1", agent, 403, "This key only works at /mcp."), ("/mcp", gone, 401, "Send a Plugway key"),
             ("/mcp", reader, 403, "This key can only read over REST."), (f"{API}/sets", reader, 403, "This key can only read."),
             (f"{API}/apps", None, 401, "Sign in first.")]
    opened = 0

    async def one(http: httpx.AsyncClient, n: int) -> None:
        nonlocal opened
        path, who, status, sentence = cases[n % len(cases)]
        headers = {"Authorization": f"Bearer {who.token}"} if who else {}

        async def trace(event: str, info: Any) -> None:
            nonlocal opened
            opened += event == "connection.connect_tcp.complete"

        r = await http.post(url + path, headers=headers, content=b"x" * (500 + n * 997), extensions={"trace": trace})
        assert (r.status_code, r.json()["detail"][:len(sentence)]) == (status, sentence)

    async def line(first: int) -> None:
        async with httpx.AsyncClient(timeout=10) as http:
            for n in range(first, 200, 4):
                await one(http, n)

    await asyncio.gather(*(line(i) for i in range(4)))
    assert opened == 4      # every connection was used to the end


async def test_a_body_that_is_too_large_or_never_comes(base: tuple[Site, str], monkeypatch: pytest.MonkeyPatch) -> None:
    site, url = base
    monkeypatch.setattr(guard, "DRAIN_S", 0.2)
    port = int(url.rpartition(":")[2])

    async def ask(size: int) -> bytes:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(f"POST {API}/apps HTTP/1.1\r\nHost: plugway\r\nAuthorization: Bearer {site.token}x\r\nContent-Length: {size}\r\n\r\n{{".encode())
        async with asyncio.timeout(5):
            answer = await reader.read()        # ends because the server closes
        writer.close()
        return answer

    for size in (100, guard.BODY_LIMIT + 1):
        answer = (await ask(size)).lower()
        assert answer.startswith(b"http/1.1 401") and b"connection: close" in answer and b"sign in first." in answer
