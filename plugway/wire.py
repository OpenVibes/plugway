"""One MCP connection to an app over streamable HTTP, and what the HTTP and stdio connections share.

Written by hand instead of with the SDK's client, because Plugway must know for each failure whether the app may already
have run the call (`AppError.reached`), one failed call must not end the others on the same session, and a cancelled call
must close its request at once."""

from __future__ import annotations

import asyncio
import itertools
import json
import ssl
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any, AsyncIterator
from urllib.parse import urljoin, urlsplit

import httpx
from mcp.types import LATEST_PROTOCOL_VERSION

from . import __version__
from .foreign import loads
from .tasks import Tasks

ANSWER_LIMIT = 64 << 20
HANDSHAKE_S = 20.0
MOST_TOOLS, MOST_PAGES, LIST_S = 2000, 200, 60.0


class AppError(Exception):
    """An app couldn't be asked, or didn't answer. `reached`: the call may have been run, so it must not be sent again."""

    def __init__(self, detail: str, reached: bool = False) -> None:
        super().__init__(detail)
        self.detail, self.reached = detail, reached


class Stale(AppError):
    """The app doesn't know the session any more. It refused the message without running anything."""


class Answered(AppError):
    """The app itself said no, with a JSON-RPC error."""


class Unreachable(AppError):
    """Nothing answers: the app is probably not running."""


class Link:
    """A connection to one app. `request` may be used by many calls at the same time."""

    def __init__(self) -> None:
        self.ids = itertools.count(1)
        self.info: dict[str, Any] = {}          # the app's answer to initialize
        self.alive = True

    async def request(self, method: str, params: dict[str, Any] | None = None, timeout: float = HANDSHAKE_S) -> dict[str, Any]:
        rid = next(self.ids)
        msg = {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}
        try:
            async with asyncio.timeout(timeout):
                return self._result(await self._exchange(msg))
        except TimeoutError:
            self._give_up(rid, method)
            raise AppError(f"It didn't answer within {timeout:g} s.", reached=True) from None
        except asyncio.CancelledError:
            self._give_up(rid, method)
            raise

    @staticmethod
    def _result(answer: dict[str, Any]) -> dict[str, Any]:
        if "error" in answer:
            e = answer["error"] if isinstance(answer["error"], dict) else {}
            raise Answered(str(e.get("message") or "It answered with an error.")[:2000], reached=True)
        result = answer.get("result")
        return result if isinstance(result, dict) else {}

    async def handshake(self, timeout: float = HANDSHAKE_S) -> dict[str, Any]:
        self.info = await self.request("initialize", {
            "protocolVersion": LATEST_PROTOCOL_VERSION, "capabilities": {},
            "clientInfo": {"name": "plugway", "version": __version__}}, timeout)
        async with asyncio.timeout(timeout):
            await self.notify("notifications/initialized")
        return self.info

    async def tools(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        cursor = None
        try:
            async with asyncio.timeout(LIST_S):
                for _ in range(MOST_PAGES):
                    page = await self.request("tools/list", {"cursor": cursor} if cursor else {})
                    found = page.get("tools")
                    out += [t for t in (found if isinstance(found, list) else []) if isinstance(t, dict) and isinstance(t.get("name"), str)]
                    cursor = page.get("nextCursor")
                    if not cursor or len(out) >= MOST_TOOLS:
                        return out[:MOST_TOOLS]
        except TimeoutError:
            pass
        raise AppError("Its list of tools doesn't end.")

    def _give_up(self, rid: int, method: str) -> None:
        raise NotImplementedError

    async def _exchange(self, msg: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        raise NotImplementedError

    async def close(self) -> None:
        raise NotImplementedError


def reply_to(msg: dict[str, Any]) -> dict[str, Any]:
    """The answer to a request an app sends us: pings are answered, sampling and the like aren't offered."""
    if msg.get("method") == "ping":
        return {"jsonrpc": "2.0", "id": msg["id"], "result": {}}
    return {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "Plugway doesn't offer this."}}


def http_client() -> httpx.AsyncClient:
    """One client for all apps. No cookies (they would mix apps on the same host), no proxies or .netrc from the
    environment, no redirects followed by itself, and no limit an app with many slow calls could use up for the others."""
    return httpx.AsyncClient(
        cookies=CookieJar(DefaultCookiePolicy(allowed_domains=[])), trust_env=False, follow_redirects=False,
        verify=ssl.create_default_context(), timeout=httpx.Timeout(None, connect=5.0),
        limits=httpx.Limits(max_connections=None, max_keepalive_connections=64, keepalive_expiry=3.0))


class HttpLink(Link):
    def __init__(self, client: httpx.AsyncClient, url: str, headers: dict[str, str], tasks: Tasks) -> None:
        super().__init__()
        self.client, self.url, self.tasks = client, url, tasks
        self.headers = {**headers, "Accept": "application/json, text/event-stream", "Content-Type": "application/json",
                        "User-Agent": f"plugway/{__version__}"}
        self.session: str | None = None
        self.keyed = bool(headers)

    async def handshake(self, timeout: float = HANDSHAKE_S) -> dict[str, Any]:
        info = await super().handshake(timeout)
        self.headers["Mcp-Protocol-Version"] = str(info.get("protocolVersion") or LATEST_PROTOCOL_VERSION)[:40]
        return info

    async def _exchange(self, msg: dict[str, Any]) -> dict[str, Any]:
        r = await self._post(msg)
        try:
            await self._check(r)
            if msg["method"] == "initialize" and r.headers.get("mcp-session-id"):
                self.session = r.headers["mcp-session-id"]
            async for m in self._messages(r):
                if "method" not in m and str(m.get("id")) == str(msg["id"]):
                    return m
                if "method" in m and m.get("id") is not None:
                    self.tasks.spawn(self._quietly(reply_to(m)))
        except (httpx.HTTPError, httpx.StreamError):
            raise AppError("The connection broke before it answered.", reached=True) from None
        finally:
            await r.aclose()
        raise AppError("It closed the connection without an answer.", reached=True)

    async def _post(self, msg: dict[str, Any]) -> httpx.Response:
        headers = {**self.headers, **({"Mcp-Session-Id": self.session} if self.session else {})}
        body, url = json.dumps(msg, ensure_ascii=False).encode(), self.url
        try:
            for _ in range(3):
                r = await self.client.send(self.client.build_request("POST", url, content=body, headers=headers), stream=True)
                to = _same_host(url, r.headers.get("location") or "") if r.status_code in (307, 308) else None
                if to is None:
                    return r
                await r.aclose()
                url = to
        except (httpx.ConnectError, httpx.ConnectTimeout):
            raise Unreachable("Nothing answers at its address.") from None
        except (httpx.InvalidURL, httpx.UnsupportedProtocol):
            raise AppError("Its address isn't a valid http:// or https:// address.") from None
        except httpx.HTTPError:
            raise AppError("The connection broke before it answered.", reached=True) from None
        raise AppError("Its address redirects in a circle.")

    async def _check(self, r: httpx.Response) -> None:
        code = r.status_code
        if code < 300:
            return
        if code < 400:
            raise AppError("Its address redirects somewhere else. Use the final address.")
        if code == 401:
            raise AppError("It refused the key." if self.keyed else "It wants a key.")
        if code == 403:
            raise AppError("It says this key isn't allowed to do that.")
        text = b""
        async for chunk in r.aiter_bytes():
            text += chunk
            if len(text) > 4000:
                break
        if self.session and (code == 404 or (code == 400 and b"session" in text.lower())):
            raise Stale("It doesn't know the session any more.")
        if code in (404, 405):
            raise AppError("There's no MCP server at that address.")
        if code in (502, 503, 504):
            raise Unreachable(f"It isn't available right now (it answered {code}).", reached=True)
        raise AppError(f"It answered with the error {code}.", reached=code >= 500)

    async def _messages(self, r: httpx.Response) -> AsyncIterator[dict[str, Any]]:
        """The JSON-RPC messages in an answer: one JSON body, or Server-Sent Events as they arrive."""
        events = "text/event-stream" in r.headers.get("content-type", "")
        size, start, buf, data = 0, 0, bytearray(), []
        async for chunk in r.aiter_bytes():
            size += len(chunk)
            if size > ANSWER_LIMIT:
                raise AppError("Its answer is larger than 64 MB.", reached=True)
            buf += chunk
            while events and (end := buf.find(b"\n", start)) >= 0:
                line = bytes(buf[:end]).rstrip(b"\r")
                del buf[:end + 1]
                start = 0
                if line.startswith(b"data:"):
                    data.append(line[5:].strip())
                elif not line and any(data):
                    for m in _parse(b"\n".join(data)):
                        yield m
                    data = []
            start = len(buf)
        if buf and not events:
            for m in _parse(bytes(buf)):
                yield m

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        r = await self._post({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})
        try:
            await self._check(r)
        finally:
            await r.aclose()

    async def _quietly(self, msg: dict[str, Any]) -> None:
        try:
            async with asyncio.timeout(5):
                await (await self._post(msg)).aclose()
        except (AppError, TimeoutError):
            pass

    def _give_up(self, rid: int, method: str) -> None:
        if method != "initialize":
            self.tasks.spawn(self._quietly({"jsonrpc": "2.0", "method": "notifications/cancelled",
                                            "params": {"requestId": rid, "reason": "The caller stopped waiting."}}))

    async def close(self) -> None:
        self.alive = False
        if not self.session:
            return
        try:
            async with asyncio.timeout(3):
                await self.client.delete(self.url, headers={**self.headers, "Mcp-Session-Id": self.session})
        except (httpx.HTTPError, TimeoutError):
            pass


def _same_host(url: str, location: str) -> str | None:
    """Where a redirect leads, if that is the same server. /mcp → /mcp/ is common; anywhere else, the key would go to a stranger."""
    try:
        to = urljoin(url, location)
        return to if urlsplit(to)[:2] == urlsplit(url)[:2] else None
    except ValueError:
        return None


def _parse(body: bytes) -> list[dict[str, Any]]:
    try:
        got = loads(body)
    except ValueError:
        raise AppError("It answered with something that isn't MCP.", reached=True) from None
    return [m for m in (got if isinstance(got, list) else [got]) if isinstance(m, dict)]
