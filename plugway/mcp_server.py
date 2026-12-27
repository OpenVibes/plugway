"""MCP at /mcp: streamable HTTP without server-side sessions, with JSON answers.

Written out instead of using the SDK's server, because what is needed is small and three things matter here: instructions
and tools differ per key, an agent that hangs up must stop its call at once, and a call shouldn't wait for machinery that
exists for streams and stored sessions."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import secrets
import time
from contextlib import suppress
from typing import Any, Callable

from mcp.shared.version import SUPPORTED_PROTOCOL_VERSIONS
from mcp.types import LATEST_PROTOCOL_VERSION, ContentBlock
from pydantic import TypeAdapter, ValidationError
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response
from starlette.types import Receive, Scope, Send

from . import __version__
from .agents import Agents
from .auth import Auth
from .db import DB, PlugwayError
from .deps import read_token
from .foreign import loads
from .gateway import Caller, Refused
from .guard import drain

log = logging.getLogger("plugway")
BODY_LIMIT = 16 << 20
MOST_AT_ONCE = 50           # messages in one batch
BLOCK: TypeAdapter[Any] = TypeAdapter(ContentBlock)
Message = dict[str, Any]


class RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def agent_name(params: Message) -> str:
    """claude-code 2.1, from what the client says about itself."""
    info = params.get("clientInfo") if isinstance(params.get("clientInfo"), dict) else {}
    text = f"{info.get('name') or ''} {info.get('version') or ''}"
    return "".join(c for c in " ".join(text.split()) if c.isprintable())[:60]


def new_session(agent: str) -> str:
    """Nothing is stored for it: it only carries the agent's name to the calls that follow."""
    return f"{secrets.token_hex(8)}.{base64.urlsafe_b64encode(agent.encode()).decode().rstrip('=')}"


def agent_of(session: str) -> str:
    name = session.partition(".")[2]
    try:
        text = base64.b64decode(name + "=" * (-len(name) % 4), altchars=b"-_", validate=True).decode()
    except (binascii.Error, ValueError):
        return ""
    return text[:60] if text.isprintable() else ""


def valid_blocks(content: list[Message]) -> list[Message]:
    """Clients refuse a whole answer over one malformed block, so such a block is passed on as text."""
    out = []
    for block in content:
        try:
            if block.get("type") != "text":
                BLOCK.validate_python(block)
            out.append(block)
        except ValidationError:
            out.append({"type": "text", "text": json.dumps(block, ensure_ascii=False)[:2000]})
    return out


class McpServer:
    def __init__(self, auth: Auth, db: DB, agents: Agents, clock: Callable[[], float] = time.time) -> None:
        self.auth, self.db, self.agents, self.clock = auth, db, agents, clock
        self.running: dict[asyncio.Task[Any], tuple[int, str, Any]] = {}         # work → (key, session, request id)

    # ---------------------------------------------------------------- HTTP

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope, receive)
        try:
            response = await self._answer(request)
        except ClientDisconnect:
            return
        if response:
            await response(scope, receive, send)

    async def _answer(self, r: Request) -> Response | None:
        async def no(status: int, detail: str, **headers: str) -> Response:
            return JSONResponse({"detail": detail}, status_code=status,
                                headers={k.replace("_", "-"): v for k, v in headers.items()} | await drain(r.scope, r.receive))

        token, by_cookie = read_token(r.headers, r.cookies)
        got = None if by_cookie else self.auth.check(token)
        key = got[2] if got else None
        if not key:
            return await no(401, "Send a Plugway key: Authorization: Bearer pwk_…", WWW_Authenticate="Bearer")
        if key["scope"] == "read":
            return await no(403, "This key can only read over REST. Make one with the scope agent for agents.")
        if r.method == "DELETE":
            return Response(status_code=200)
        if r.method != "POST":
            return await no(405, "Plugway answers each POST itself and has no stream to listen to.", Allow="POST, DELETE")
        version = r.headers.get("mcp-protocol-version")
        if version and version not in SUPPORTED_PROTOCOL_VERSIONS:
            return await no(400, f"Unknown MCP protocol version {version[:20]}.")
        body = bytearray()
        async for chunk in r.stream():
            body += chunk
            if len(body) > BODY_LIMIT:
                return JSONResponse({"detail": "That's larger than 16 MB."}, status_code=413, headers={"Connection": "close"})
        try:
            sent = loads(body)
        except ValueError:
            return JSONResponse(_error(None, -32700, "That isn't JSON."), status_code=400)
        many = sent if isinstance(sent, list) else [sent]
        if not many or not all(isinstance(m, dict) for m in many):
            return JSONResponse(_error(None, -32600, "Send a JSON-RPC message."), status_code=400)
        if len(many) > MOST_AT_ONCE:
            return JSONResponse(_error(None, -32600, f"Send at most {MOST_AT_ONCE} messages at once."), status_code=400)
        return await self._work(r, key, many, isinstance(sent, list))

    async def _work(self, r: Request, key: dict[str, Any], many: list[Message], batch: bool) -> Response | None:
        session = r.headers.get("mcp-session-id") or ""
        headers = {}
        first = next((m for m in many if m.get("method") == "initialize"), None)
        if first:
            session = headers["Mcp-Session-Id"] = new_session(agent_name(_params(first)))
        who = Caller(key, agent_of(session) or key["last_agent"] or "")
        for m in many:
            if m.get("method") == "notifications/cancelled":
                self._cancel((key["id"], session, _hashable(_params(m).get("requestId"))))
        asked = [m for m in many if m.get("id") is not None and isinstance(m.get("method"), str)]
        if not asked:
            return Response(status_code=202)
        work = [asyncio.create_task(self._one(who, m)) for m in asked]
        for m, t in zip(asked, work):
            self.running[t] = (key["id"], session, _hashable(m["id"]))
        gone = asyncio.create_task(_hung_up(r))
        everything = asyncio.gather(*work, return_exceptions=True)
        try:
            await asyncio.wait({everything, gone}, return_when=asyncio.FIRST_COMPLETED)
            if not everything.done():
                return None
            answers = [a if isinstance(a, dict) else _error(m["id"], -32800, "This request was cancelled.")
                       for m, a in zip(asked, everything.result())]
            return JSONResponse(answers if batch else answers[0], headers=headers)
        finally:
            gone.cancel()
            for t in work:
                t.cancel()
                self.running.pop(t, None)
            with suppress(asyncio.CancelledError):
                await everything

    def drop_key(self, key_id: int) -> None:
        """Stops whatever a revoked key is still doing."""
        for task, (k, _, _) in list(self.running.items()):
            if k == key_id:
                task.cancel()

    def _cancel(self, where: tuple[int, str, Any]) -> None:
        """Two clients that share a key and send no session also share request ids: then nobody knows whose call is meant."""
        meant = [t for t, w in self.running.items() if w == where]
        if len(meant) == 1:
            meant[0].cancel()

    # ---------------------------------------------------------------- JSON-RPC

    async def _one(self, who: Caller, m: Message) -> Message:
        try:
            return {"jsonrpc": "2.0", "id": m["id"], "result": await self._method(who, m["method"], _params(m))}
        except RpcError as e:
            return _error(m["id"], e.code, e.message)
        except PlugwayError as e:
            return _error(m["id"], -32603, e.detail)
        except Refused as e:
            return _error(m["id"], -32603, str(e))
        except Exception:       # noqa: BLE001 - the agent gets an answer whatever went wrong here
            log.exception("An MCP request failed")
            return _error(m["id"], -32603, "Plugway itself failed. Its log says why.")

    async def _method(self, who: Caller, method: str, params: Message) -> Message:
        if method == "initialize":
            return self._initialize(who, params)
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": self.agents.tools_for(self.agents.gateway.scope(who))}
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments")
            if not isinstance(name, str) or not name:
                raise RpcError(-32602, "Say which tool.")
            result = await self.agents.run(who, name, args if isinstance(args, dict) else {})
            return {"content": valid_blocks(result["content"]), "isError": result["isError"]}
        raise RpcError(-32601, f"Plugway doesn't know {method[:60]}.")

    def _initialize(self, who: Caller, params: Message) -> Message:
        scope = self.agents.gateway.scope(who)
        view = scope.view
        if not who.agent.startswith("plugway-cli"):         # the command line loads no tools into a model, so it saves none
            cost = self.agents.costs(view)
            self.db.insert("starts", {"at": self.clock(), "key_id": who.key["id"], "agent": who.agent, "through": cost["total"], "direct": cost["direct"]})
        if who.agent:
            self.db.update("keys", who.key["id"], {"last_agent": who.agent})
        asked = params.get("protocolVersion")
        return {"protocolVersion": asked if asked in SUPPORTED_PROTOCOL_VERSIONS else LATEST_PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}}, "serverInfo": {"name": "plugway", "version": __version__},
                "instructions": self.agents.welcome.text(view, full=scope.full)}


async def _hung_up(r: Request) -> None:
    while (await r.receive())["type"] != "http.disconnect":
        pass


def _params(m: Message) -> Message:
    return m["params"] if isinstance(m.get("params"), dict) else {}


def _hashable(rid: Any) -> Any:
    return rid if isinstance(rid, (int, str)) else repr(rid)


def _error(rid: Any, code: int, message: str) -> Message:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}
