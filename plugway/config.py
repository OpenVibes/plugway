"""Settings, all from environment variables (PLUGWAY_*). Limits people may change later live in prefs.py."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo


def _int(value: str | None, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(value))) if value else default
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    data: Path = Path("/data")
    bind: str = "0.0.0.0"
    port: int = 8640
    public_url: str = ""
    registration: str = "closed"                # closed | open
    tz: str = "UTC"
    tray: str = "/tray/tray.sock"               # a socket path, "inline" or "off"
    power: str = "/power/power.sock"            # a socket path or "off"
    app_host: str = "127.0.0.1"                 # where the catalogue looks for apps
    log_days: int = 30
    background: bool = True                     # tests switch the health and clean-up loops off

    @classmethod
    def from_env(cls) -> "Settings":
        e = os.environ.get
        tz = (e("PLUGWAY_TZ") or "UTC").strip()
        try:
            ZoneInfo(tz)
        except (KeyError, ValueError, OSError):
            tz = "UTC"
        return cls(
            data=Path(e("PLUGWAY_DATA") or "/data"),
            bind=e("PLUGWAY_BIND") or "0.0.0.0",
            port=_int(e("PLUGWAY_PORT"), 8640, 1, 65535),
            public_url=(e("PLUGWAY_PUBLIC_URL") or "").strip().rstrip("/"),
            registration="open" if (e("PLUGWAY_REGISTRATION") or "").strip().lower() == "open" else "closed",
            tz=tz,
            tray=(e("PLUGWAY_TRAY") or "/tray/tray.sock").strip(),
            power=(e("PLUGWAY_POWER") or "/power/power.sock").strip(),
            app_host=(e("PLUGWAY_APP_HOST") or "127.0.0.1").strip(),
            log_days=_int(e("PLUGWAY_LOG_DAYS"), 30, 1, 365),
        )
