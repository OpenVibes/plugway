"""A small stand-in for the parts of a Plugway server that the CLI talks to (CONTRACT §3 to §8 and §10)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

FULL, AGENT, READ, SESSION = "pwk_full_Zq81secretFULL", "pwk_agent_Lm42secretAGENT", "pwk_read_Ty93", "pws_session1"
PASSWORD = "demo-password-1"


def app(slug, url="", **more):
    base = {"slug": slug, "name": slug.title(), "transport": "http", "url": url, "command": "", "args": [],
            "env_names": [], "mode": "on_demand", "state": "asleep"}
    return dict(base, **more)


def default_apps():
    return [
        app("texloft", "http://127.0.0.1:9101/mcp"),
        app("files", transport="stdio", command="npx", args=["-y", "files-mcp"], env_names=["FILES_TOKEN"]),
        app("daytrail", "http://127.0.0.1:9102/mcp", mode="disconnected", state="disconnected"),
        app("ledger", "http://127.0.0.1:9103/mcp"),
    ]


class Standin:
    def __init__(self):
        self.reset()
        standin = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                standin.handle(self, "GET")

            def do_POST(self):
                standin.handle(self, "POST")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, args=(0.05,), daemon=True).start()

    def reset(self):
        self.apps = default_apps()
        self.visible = ["texloft", "files", "daytrail"]  # what the agent key's profile shows
        self.requests = []
        self.report = None
        self.calls = []

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def handle(self, h, method):
        url = urlsplit(h.path)
        length = int(h.headers.get("Content-Length") or 0)
        body = json.loads(h.rfile.read(length) or b"null")
        token = (h.headers.get("Authorization") or "")[7:]
        self.requests.append((method, url.path, body))
        status, answer = self.route(method, url.path, parse_qs(url.query), body, token)
        data = b"" if answer is None else json.dumps(answer).encode()
        h.send_response(status)
        h.send_header("Content-Type", "application/json")
        h.send_header("Content-Length", str(len(data)))
        h.end_headers()
        h.wfile.write(data)

    def route(self, method, path, query, body, token):
        if path == "/api/v1/health":
            return 200, {"app": "plugway", "version": "0.1.0", "ok": True}
        if path == "/api/v1/auth/login":
            if body["password"] != PASSWORD:
                return 401, {"detail": "Wrong email or password."}
            return 200, {"token": SESSION, "user": {"id": 1}}
        if path == "/mcp":
            if token not in (FULL, AGENT):
                return 401, {"detail": "Sign in with an agent key."}
            return self.mcp(body)
        if token == SESSION and path == "/api/v1/keys":
            return 200, {"key": {"id": 2}, "token": FULL}
        if token == SESSION and path == "/api/v1/auth/logout":
            return 200, {"ok": True}
        if token == AGENT:
            return 403, {"detail": "This key is for agents only."}
        if token not in (FULL, READ) or (token == READ and method != "GET"):
            return 401, {"detail": "Sign in first."}
        return self.rest(method, path[len("/api/v1"):], query, body)

    def rest(self, method, path, query, body):
        if path == "/apps":
            return 200, {"apps": self.apps, "totals": {"apps": len(self.apps), "on": 1, "asleep": 3}}
        if path == "/approvals":
            return 200, {"approvals": [], "pending": 2}
        if path == "/import/report":
            self.report = body
            return 200, {"ok": True}
        if path.startswith("/apps/") and path.endswith("/power"):
            if path == "/apps/scanner/power" and not body.get("confirm"):
                return 409, {"detail": "Other things use Scanner: the scan button."}
            return 200, {"app": {"name": path.split("/")[2].title(), "state": "waking" if body["on"] else "asleep"}}
        if path == "/sets":
            return 200, {"sets": [{"id": 4, "name": "Paper", "apps": ["texloft"], "on": False}]}
        if path == "/sets/4/switch":
            return 200, {"set": {"id": 4, "name": "Paper", "apps": ["texloft"], "on": body["on"]}}
        if path == "/calls":
            return 200, {"calls": self.calls, "next_before": None}
        return 404, {"detail": "Nothing here."}

    def mcp(self, body):
        method = body.get("method")
        if "id" not in body:
            return 202, None

        def result(value):
            return 200, {"jsonrpc": "2.0", "id": body["id"], "result": value}

        if method == "initialize":
            return result({"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                           "serverInfo": {"name": "plugway", "version": "0.1.0"}})
        name, args = body["params"]["name"], body["params"]["arguments"]
        text, failed = f"{name} {json.dumps(args, sort_keys=True)}", False
        if name == "apps":
            text = "\n".join(f"- {slug} (asleep, wakes when called, 3 tools): About." for slug in self.visible)
        if name == "call" and args.get("tool") == "texloft.fail":
            text, failed = "FAILED: Texloft is down since 10:42.", True
        if name == "call" and args.get("tool") == "texloft.ask":
            text = "NOT DONE: waiting for approval #12."
        content = [{"type": "text", "text": text}]
        if args.get("tool") == "texloft.picture":
            content.append({"type": "image", "mimeType": "image/png", "data": "A" * 4000})
        return result({"content": content, "isError": failed})
