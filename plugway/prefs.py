"""Limits and links people can change while Plugway runs. Kept in the database; the environment gives the first values."""

from __future__ import annotations

from typing import Any

from .addresses import checked
from .config import Settings
from .db import DB, Invalid, jdump, jload
from .secret import Vault, secret_in_url

LIMITS = {                                  # name: (default, lowest, highest)
    "answer_limit": (20_000, 1_000, 500_000),
    "ask_wait_s": (45, 0, 300),
    "call_timeout_s": (180, 5, 3_600),
    "wake_timeout_s": (60, 5, 600),
    "log_days": (30, 1, 365),
}
LINKS = ("pingmail", "webyard")


class Prefs:
    def __init__(self, db: DB, settings: Settings, vault: Vault) -> None:
        self.db, self.vault, self.log_days = db, vault, settings.log_days
        self.values: dict[str, Any] = {}
        self.reload()

    def reload(self) -> None:
        self.values = {k: v[0] for k, v in LIMITS.items()} | {"log_days": self.log_days}
        self.values |= {f"link:{name}": {"url": "", "secret": None, "on": False, "error": None} for name in LINKS}
        self.values |= {r["k"]: jload(r["v"]) for r in self.db.q("SELECT k, v FROM settings")}

    def __getitem__(self, name: str) -> Any:
        return self.values[name]

    def get(self, name: str, default: Any = None) -> Any:
        return self.values.get(name, default)

    def set(self, name: str, value: Any) -> None:
        self.db.x("INSERT INTO settings(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (name, jdump(value)))
        self.values[name] = value

    def limits(self) -> dict[str, int]:
        return {k: self.values[k] for k in LIMITS}

    def set_limits(self, new: dict[str, Any]) -> None:
        for k, v in new.items():
            _, lo, hi = LIMITS[k]
            if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
                raise Invalid(f"{k} must be a whole number from {lo:,} to {hi:,}.")
        for k, v in new.items():
            self.set(k, v)

    # ---------------------------------------------------------------- links to other apps

    def link(self, name: str) -> dict[str, Any]:
        """{url, key, on, error} with the key in the clear, for the code that uses the link."""
        v = self.values[f"link:{name}"]
        return {"url": v["url"], "key": self.vault.open(v["secret"]), "on": bool(v["on"]), "error": v["error"]}

    def links_out(self) -> dict[str, Any]:
        return {n: {"url": v["url"], "has_key": bool(v["secret"]), "on": bool(v["on"]), "error": v["error"]}
                for n in LINKS for v in [self.values[f"link:{n}"]]}

    def set_link(self, name: str, url: str | None = None, key: str | None = None, on: bool | None = None,
                 error: str | None = None) -> None:
        v = dict(self.values[f"link:{name}"])
        if url is not None:
            url = checked(url).rstrip("/")
            if secret_in_url(url):
                raise Invalid("Put the key in the key field, not in the address.")
            v["url"] = url
        if key is not None:
            v["secret"] = self.vault.lock(key.strip())
        if on is not None:
            v["on"] = on
        if v["on"] and not (v["url"] and v["secret"]):
            raise Invalid("Give an address and a key before switching this on.")
        self.set(f"link:{name}", {**v, "error": error})
