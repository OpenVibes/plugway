"""`plugway serve`, `plugway demo`, and what an admin does on the server itself: create-key, reset-password, health.

(The `plugway` command people use on their own computers is client/plugway.py, served at /cli.py.)"""

from __future__ import annotations

import argparse
import json
import logging
import secrets
import sys
import urllib.request

from .config import Settings


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="plugway", description="The Plugway server and its admin commands")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the server (settings come from PLUGWAY_* variables)")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    d = sub.add_parser("demo", help="run a throwaway server with made-up apps")
    d.add_argument("--port", type=int, default=8641, help="its apps use the next port (default: 8641)")
    k = sub.add_parser("create-key", help="make a key and print it once")
    k.add_argument("--email", required=True)
    k.add_argument("--name", required=True)
    k.add_argument("--scope", choices=("agent", "full", "read"), default="agent")
    k.add_argument("--profile", help="the profile's name (default: the default profile)")
    r = sub.add_parser("reset-password", help="set a new random password, print it and sign the account out everywhere")
    r.add_argument("--email", required=True)
    sub.add_parser("health", help="ask the running server whether it is well (exit code 0 or 1)")
    return p


def _serve(st: Settings, host: str | None, port: int | None) -> int:
    import uvicorn

    from .app import create_app

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # agents wait inside a request while a person decides, so open requests don't hold up a restart for long
    uvicorn.run(create_app(st), host=host or st.bind, port=port or st.port, proxy_headers=False, access_log=False, timeout_graceful_shutdown=5)
    return 0


def _health(st: Settings) -> int:
    host = "127.0.0.1" if st.bind in ("0.0.0.0", "::") else st.bind
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://{host}:{st.port}/api/v1/health", timeout=5) as r:
            ok = json.load(r).get("ok") is True
    except (OSError, ValueError):
        ok = False
    print("ok" if ok else f"Plugway doesn't answer on port {st.port}.", file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


def _admin(st: Settings, a: argparse.Namespace) -> int:
    from .auth import Auth
    from .core import DB_NAME
    from .db import DB, PlugwayError

    if not (st.data / DB_NAME).is_file():
        print(f"There is no Plugway data in {st.data}. Set PLUGWAY_DATA, or start the server once.", file=sys.stderr)
        return 2
    db = DB(st.data / DB_NAME)
    auth = Auth(db)
    user = auth.find_user(a.email)
    if not user:
        print(f"There is no account with the email {a.email}.", file=sys.stderr)
        return 2
    try:
        if a.cmd == "reset-password":
            new = secrets.token_urlsafe(14)
            auth.set_password(user["id"], new)
            print(f"New password for {user['email']}: {new}\nIt is signed out everywhere. Change the password after signing in.")
            return 0
        profile = db.val("SELECT id FROM profiles WHERE name=? COLLATE NOCASE", (a.profile,)) if a.profile else None
        if a.profile and not profile:
            print(f"There is no profile called {a.profile}.", file=sys.stderr)
            return 2
        print(auth.make_key(user["id"], a.name, a.scope, profile)[0])
        return 0
    except PlugwayError as e:
        print(e.detail, file=sys.stderr)
        return 2


def main(argv: list[str] | None = None) -> int:
    a = _parser().parse_args(argv)
    if a.cmd == "demo":
        from .demo import run_demo

        return run_demo(a.port)
    st = Settings.from_env()
    return _serve(st, a.host, a.port) if a.cmd == "serve" else _health(st) if a.cmd == "health" else _admin(st, a)


if __name__ == "__main__":
    sys.exit(main())
