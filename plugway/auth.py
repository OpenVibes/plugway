"""Accounts, passwords, sessions and keys.

The first account is the owner; more accounts need PLUGWAY_REGISTRATION=open. Sessions (`pws_…`) last 30 days and slide
while in use, keys (`pwk_…`) last until revoked. Passwords use scrypt; tokens are stored as SHA-256 hashes only."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from .db import DB, Conflict, Forbidden, Invalid, NotFound, TooMany, Unauthorized, iso

SESSION, KEY = "pws_", "pwk_"
MIN_PASSWORD = 10
SESSION_DAYS = 30
MOST_NAMES = 20_000         # with recent wrong attempts; beyond that the oldest are forgotten
SCOPES = ("agent", "full", "read")
# Each scrypt takes 32 MB and a tenth of a second. A flood of sign-ins must take neither all memory nor the threads that
# serve files, so it has two threads of its own, and those beyond a short queue are turned away.
MOST_WAITING = 30


def _h(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int, size: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=size)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt$32768$8$1${salt.hex()}${_scrypt(password, salt, 2**15, 8, 1, 32).hex()}"


def verify_password(stored: str, password: str) -> bool:
    try:
        _, n, r, p, salt, dk = stored.split("$")
        want = bytes.fromhex(dk)
        return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt), int(n), int(r), int(p), len(want)), want)
    except ValueError:
        return False


def _check_password(password: str) -> None:
    if len(password or "") < MIN_PASSWORD:
        raise Invalid(f"Use at least {MIN_PASSWORD} characters for the password.")
    if len(password) > 256:
        raise Invalid("Use at most 256 characters for the password.")


class Throttle:
    """At most `limit` failures per name in `window` seconds. An attempt counts until it turns out right, so many
    guesses at the same moment can't slip through together."""

    def __init__(self, clock: Callable[[], float], limit: int = 5, window: float = 600) -> None:
        self.clock, self.limit, self.window = clock, limit, window
        self._tries: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def attempt(self, name: str) -> None:
        with self._lock:
            t = self.clock()
            if len(self._tries) >= MOST_NAMES:
                fresh = sorted((k for k, v in self._tries.items() if 0 <= t - v[-1] < self.window), key=lambda k: self._tries[k][-1])
                self._tries = {k: self._tries[k] for k in fresh[-MOST_NAMES // 2:]}
            recent = [x for x in self._tries.get(name, []) if 0 <= t - x < self.window]     # < 0: the clock was set back
            if len(recent) >= self.limit:
                raise TooMany("Too many wrong attempts. Wait 10 minutes and try again.")
            self._tries[name] = [*recent, t]

    def succeeded(self, name: str) -> None:
        with self._lock:
            self._tries.pop(name, None)


class Auth:
    def __init__(self, db: DB, registration: str = "closed", clock: Callable[[], float] = time.time):
        self.db, self.registration, self.clock = db, registration, clock
        self.throttle = Throttle(clock)
        self._touched: dict[tuple[str, int], float] = {}
        self._hashing, self._waiting = ThreadPoolExecutor(2, "password"), 0
        self._nobody = hash_password(secrets.token_hex(8))      # so an unknown email takes as long as a known one

    async def in_turn(self, work: Callable[[], Any]) -> Any:
        """Runs something that hashes a password, away from the event loop."""
        if self._waiting >= MOST_WAITING:
            raise TooMany("Too many people are signing in right now. Try again in a minute.")
        self._waiting += 1
        try:
            return await asyncio.get_running_loop().run_in_executor(self._hashing, work)
        finally:
            self._waiting -= 1

    def close(self) -> None:
        self._hashing.shutdown(wait=False, cancel_futures=True)

    # ---------------------------------------------------------------- accounts

    @staticmethod
    def user_out(u: dict[str, Any]) -> dict[str, Any]:
        return {"id": u["id"], "email": u["email"], "name": u["name"] or u["email"].split("@")[0], "role": u["role"],
                "created_at": iso(u["created_at"])}

    def has_users(self) -> bool:
        return bool(self.db.val("SELECT 1 FROM users LIMIT 1"))

    def registration_open(self) -> bool:
        return self.registration == "open" or not self.has_users()

    def find_user(self, email: str) -> dict[str, Any] | None:
        return self.db.one("SELECT * FROM users WHERE email=?", ((email or "").strip().lower(),))

    def register(self, email: str, password: str, name: str = "") -> dict[str, Any]:
        email = (email or "").strip().lower()
        if "@" not in email or "." not in email.split("@")[-1] or " " in email or len(email) > 320:
            raise Invalid("Enter a valid email address.")
        _check_password(password)
        if not self.registration_open():
            raise Forbidden("Sign-up is closed on this server.")
        hashed = hash_password(password)
        with self.db.tx():
            first = not self.has_users()
            if not first and self.registration != "open":
                raise Forbidden("Sign-up is closed on this server.")
            if self.find_user(email):
                raise Conflict("An account with this email already exists.")
            self.db.insert("users", {"email": email, "name": (name or "").strip()[:80], "password": hashed,
                                     "role": "owner" if first else "member", "created_at": self.clock()})
        return self.find_user(email) or {}

    def login(self, email: str, password: str) -> dict[str, Any]:
        email = (email or "").strip().lower()[:320]
        self.throttle.attempt(email)
        u = self.find_user(email)
        if not verify_password(u["password"] if u else self._nobody, (password or "")[:256]) or not u:
            raise Unauthorized("Wrong email or password.")
        self.throttle.succeeded(email)
        return u

    def set_password(self, user_id: int, new: str, keep_session: int | None = None) -> None:
        _check_password(new)
        hashed = hash_password(new)
        with self.db.tx():
            self.db.update("users", user_id, {"password": hashed})
            self.db.x("DELETE FROM sessions WHERE user_id=? AND id IS NOT ?", (user_id, keep_session))

    def change_password(self, user_id: int, current: str, new: str, keep_session: int | None) -> None:
        name = f"password of {user_id}"
        self.throttle.attempt(name)
        u = self.db.one("SELECT * FROM users WHERE id=?", (user_id,))
        if not u or not verify_password(u["password"], (current or "")[:256]):
            raise Unauthorized("Your current password isn't right.")
        self.throttle.succeeded(name)
        self.set_password(user_id, new, keep_session)

    # ---------------------------------------------------------------- sessions

    def open_session(self, user_id: int, device: str = "") -> str:
        raw, t = SESSION + secrets.token_urlsafe(32), self.clock()
        self.db.x("DELETE FROM sessions WHERE expires_at<?", (t,))
        self.db.insert("sessions", {"user_id": user_id, "hash": _h(raw), "device": (device or "").strip()[:80], "created_at": t,
                                    "last_used_at": t, "expires_at": t + SESSION_DAYS * 86400})
        return raw

    def close_session(self, session_id: int) -> None:
        self.db.x("DELETE FROM sessions WHERE id=?", (session_id,))

    def close_sessions(self, user_id: int) -> None:
        self.db.x("DELETE FROM sessions WHERE user_id=?", (user_id,))

    # ---------------------------------------------------------------- keys

    def make_key(self, user_id: int, name: str, scope: str = "agent", profile_id: int | None = None) -> tuple[str, dict[str, Any]]:
        name = (name or "").strip()[:80]
        if not name:
            raise Invalid("Give the key a name, for example the agent that will use it.")
        if scope not in SCOPES:
            raise Invalid("A key's scope is agent, full or read.")
        raw = KEY + secrets.token_urlsafe(32)
        kid = self.db.insert("keys", {"user_id": user_id, "name": name, "scope": scope, "profile_id": self.profile_for(profile_id),
                                      "prefix": raw[:8], "hash": _h(raw), "created_at": self.clock()})
        return raw, self.key(kid)

    def profile_for(self, profile_id: int | None) -> int:
        pid = self.db.val("SELECT id FROM profiles WHERE id=?" if profile_id else "SELECT id FROM profiles WHERE is_default=1",
                          (profile_id,) if profile_id else ())
        if not pid:
            raise Invalid("There is no such profile.")
        return int(pid)

    def key(self, key_id: int) -> dict[str, Any]:
        k = self.db.one("SELECT * FROM keys WHERE id=?", (key_id,))
        if not k:
            raise NotFound("There is no such key.")
        return k

    def change_key(self, key_id: int, name: str | None = None, profile_id: int | None = None) -> dict[str, Any]:
        k = self.key(key_id)
        self.db.update("keys", key_id, {"name": (name or "").strip()[:80] or k["name"],
                                        "profile_id": self.profile_for(profile_id) if profile_id else k["profile_id"]})
        return self.key(key_id)

    def revoke_key(self, key_id: int) -> dict[str, Any]:
        k = self.key(key_id)
        self.db.x("DELETE FROM keys WHERE id=?", (key_id,))
        return k

    # ---------------------------------------------------------------- checking a token

    def check(self, raw: str | None) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None] | None:
        """(user, session, None) or (user, None, key) for a valid token, else None. Sessions slide."""
        table = {SESSION: "sessions", KEY: "keys"}.get((raw or "")[:4])
        if not raw or not table:
            return None
        row = self.db.one(f"SELECT * FROM {table} WHERE hash=?", (_h(raw),))
        t = self.clock()
        if not row or t > (row.get("expires_at") or t):
            return None
        user = self.db.one("SELECT * FROM users WHERE id=?", (row["user_id"],))
        if not user:
            return None
        if t - self._touched.get((table, row["id"]), 0) > 60:
            self._touched[table, row["id"]] = t
            self.db.update(table, row["id"], {"last_used_at": t, **({"expires_at": t + SESSION_DAYS * 86400} if table == "sessions" else {})})
        return (user, row, None) if table == "sessions" else (user, None, row)

    def alive(self, session_id: int | None, key_id: int | None) -> bool:
        """Whether a session or key that was fine a moment ago still is (long streams and waiting calls ask this)."""
        table, row_id = ("keys", key_id) if key_id else ("sessions", session_id)
        return bool(self.db.val(f"SELECT 1 FROM {table} WHERE id=?", (row_id,)))
