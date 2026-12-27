"""SQLite storage: one file, WAL mode, a connection per thread, migrations by `PRAGMA user_version`."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence

from .schema import MIGRATIONS

ACTIVITY_COLUMNS = (("kind", "TEXT"), ("object", "TEXT"), ("title", "TEXT"), ("actor_type", "TEXT"))


class PlugwayError(Exception):
    """An error people may read: `detail` is one sentence that says what to do."""

    status = 400

    def __init__(self, detail: str = ""):
        super().__init__(detail)
        self.detail = detail


class Invalid(PlugwayError):
    status = 400


class Unauthorized(PlugwayError):
    status = 401


class Forbidden(PlugwayError):
    status = 403


class NeedsPerson(Forbidden):
    """Not for a key alone. An agent's call becomes an approval; over REST it is a plain 403."""


class NotFound(PlugwayError):
    status = 404


class Conflict(PlugwayError):
    status = 409


class TooMany(PlugwayError):
    status = 429


class BadGateway(PlugwayError):
    status = 502


def iso(ts: float | None) -> str | None:
    return None if ts is None else datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def jload(v: Any, default: Any = None) -> Any:
    if v is None or v == "":
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default


def jdump(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def like(text: str) -> str:
    """A LIKE pattern (with ESCAPE '\\') that finds `text` anywhere."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class DB:
    def __init__(self, path: Path | str, migrations: Sequence[str] = MIGRATIONS):
        self.path = str(path)
        self._local = threading.local()
        Path(self.path).touch(0o600)            # the log is private; SQLite gives its side files the same rights
        c = sqlite3.connect(self.path, timeout=30)
        try:
            c.execute("PRAGMA journal_mode=WAL")
            self._migrate(c, migrations)
            self._ensure_added(c)
        finally:
            c.close()

    @staticmethod
    def _ensure_added(c: sqlite3.Connection) -> None:
        """Additive nullable columns and indexes that keep `user_version` unchanged so older Plugway can still open the DB."""
        cols = {r[1] for r in c.execute("PRAGMA table_info(activity)")}
        if not cols:
            return
        for name, kind in ACTIVITY_COLUMNS:
            if name not in cols:
                c.execute(f"ALTER TABLE activity ADD COLUMN {name} {kind}")
        c.execute("CREATE INDEX IF NOT EXISTS activity_at ON activity(at, id)")

    def _migrate(self, c: sqlite3.Connection, migrations: Sequence[str]) -> None:
        have = c.execute("PRAGMA user_version").fetchone()[0]
        if have > len(migrations):
            raise RuntimeError(f"This database was made by a newer Plugway (schema {have}, this one knows {len(migrations)}). "
                               "Update Plugway or restore an older backup.")
        if 0 < have < len(migrations):
            keep = sqlite3.connect(f"{self.path}.v{have}.bak")
            try:
                c.backup(keep)
            finally:
                keep.close()
            Path(f"{self.path}.v{have}.bak").chmod(0o600)
        for n in range(have, len(migrations)):
            try:
                c.executescript(f"BEGIN IMMEDIATE;\n{migrations[n]}\nPRAGMA user_version={n + 1};\nCOMMIT;")
            except BaseException:
                if c.in_transaction:
                    c.execute("ROLLBACK")
                raise

    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "c", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("PRAGMA synchronous=NORMAL")
            self._local.c = c
        return c

    def q(self, sql: str, args: Any = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.x(sql, args)]

    def one(self, sql: str, args: Any = ()) -> dict[str, Any] | None:
        r = self.x(sql, args).fetchone()
        return dict(r) if r else None

    def val(self, sql: str, args: Any = (), default: Any = None) -> Any:
        r = self.x(sql, args).fetchone()
        return r[0] if r and r[0] is not None else default

    def x(self, sql: str, args: Any = ()) -> sqlite3.Cursor:
        try:
            return self.conn().execute(sql, args)
        except OverflowError:
            raise Invalid("That number is too large.") from None
        except UnicodeEncodeError:
            raise Invalid("That text holds half a character. Type it again.") from None

    def insert(self, table: str, row: dict[str, Any]) -> int:
        cols = ",".join(row)
        return int(self.x(f"INSERT INTO {table}({cols}) VALUES({','.join('?' * len(row))})", tuple(row.values())).lastrowid or 0)

    def update(self, table: str, row_id: int, fields: dict[str, Any]) -> None:
        if fields:
            self.x(f"UPDATE {table} SET {','.join(f'{k}=?' for k in fields)} WHERE id=?", (*fields.values(), row_id))

    @contextmanager
    def tx(self) -> Iterator[None]:
        c = self.conn()
        if c.in_transaction:
            yield
            return
        after: list[Callable[[], Any]] = []
        self._local.after = after
        c.execute("BEGIN IMMEDIATE")
        try:
            yield
            c.execute("COMMIT")
        except BaseException:
            self._local.after = None
            c.execute("ROLLBACK")
            raise
        self._local.after = None
        for fn in after:
            fn()

    def after(self, fn: Callable[[], Any]) -> None:
        """Run `fn` right after the current transaction commits, or immediately if none is open."""
        pending = getattr(self._local, "after", None)
        if pending is not None:
            pending.append(fn)
        else:
            fn()
