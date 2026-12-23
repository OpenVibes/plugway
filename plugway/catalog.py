"""Apps by the same makers that speak MCP, so plugging one in needs only its key."""

from __future__ import annotations

import asyncio
import time
from typing import Any
from urllib.parse import urlsplit

# slug, name, about, colour, port, key prefix
APPS = [
    ("paperloft", "Paperloft", "Your notes: search, read, write and reorganise pages.", "#FFE14D", 8800, "nsk_"),
    ("texloft", "Texloft", "Your LaTeX documents: search, read, edit and build them.", "#9ADCF0", 8950, "txk_"),
    ("refgrove", "Refgrove", "Your research papers: search, passages, citations and the map.", "#FF9DB0", 8960, "rgk_"),
    ("tasteful", "Tasteful", "Your taste library, so work comes out the way you like it.", "#B79CFF", 8820, "tsk_"),
    ("daytrail", "Daytrail", "What got made each day, and who or which agent made it.", "#E3C08D", 8940, "dtk_"),
    ("smartmail", "Ping Mail", "The inbox your agents write to: send, ask and read replies.", "#22C7B8", 8770, "smk_"),
    ("smartshop", "SmartShop", "Shopping boards with every store's price on one card.", "#FFB02E", 8910, "shk_"),
    ("webyard", "WebYard", "Every web app on your server and whether it is up.", "#4C8DFF", 8780, "wyk_"),
    ("webhand", "Webhand", "Browsers agents can use while you watch.", "#7B61FF", 8990, "whk_"),
    ("smartlab", "Smart Lab", "Notebooks, runs and trained models.", "#FF6A2B", 8900, "slk_"),
    ("printify", "Printify", "Merge, edit and print documents.", "#FF7A45", 8810, "pfk_"),
    ("surflex", "Surflex", "Your films, shows and home videos.", "#E94B5A", 8830, "sfk_"),
    ("reelwell", "Reelwell", "Your rendered videos, grouped into projects with versions.", "#22D3A6", 8880, "rwk_"),
    ("appyard", "AppYard", "Your own app store: versions, uploads and installs.", "#E5398A", 8860, "ayk_"),
    ("icon-gallery", "Icon Gallery", "Icons, wallpapers, images and frames.", "#F2B632", 8870, "igk_"),
    ("pingset", "Pingset", "Your chats and calls: read and send messages.", "#14B8A6", 8850, "psk_"),
    ("hookmill", "Hookmill", "Post ideas, drafts and a calendar from the day's work.", "#EDE35B", 8930, "hmk_"),
    ("meme-server", "Meme Server", "Memes: templates, captions and finished pictures.", "#FF8FC7", 8740, "mmk_"),
    ("juice", "Juice", "How much of each AI plan's limit is left.", "#FFC24B", 8980, "juk_"),
]
COLORS = ["#9ADCF0", "#FFE14D", "#FF9DB0", "#B79CFF", "#E3C08D", "#22C7B8", "#FFB02E", "#8BD450", "#FF8FC7", "#4C8DFF"]


def known(slug: str) -> dict[str, Any] | None:
    return next(({"about": a[2], "color": a[3]} for a in APPS if a[0] == slug), None)


def color_for(slug: str) -> str:
    app = known(slug)
    return app["color"] if app else COLORS[sum(slug.encode()) % len(COLORS)]


class Catalog:
    def __init__(self, host: str) -> None:
        self.host = host
        self._seen: tuple[float, set[str]] = (-1e9, set())

    async def _up(self, slug: str, port: int) -> str | None:
        try:
            async with asyncio.timeout(0.8):
                _, w = await asyncio.open_connection(self.host, port)
            w.close()
            return slug
        except (OSError, TimeoutError):
            return None

    async def list(self, plugged_ports: set[tuple[str, int]], plugged_slugs: set[str]) -> list[dict[str, Any]]:
        at, found = self._seen
        if time.monotonic() - at > 20:
            found = {s for s in await asyncio.gather(*(self._up(a[0], a[4]) for a in APPS)) if s}
            self._seen = (time.monotonic(), found)
        host = f"[{self.host}]" if ":" in self.host else self.host
        rows = [{"slug": s, "name": n, "about": about, "color": c, "url": f"http://{host}:{port}/mcp", "key_prefix": prefix,
                 "key_where": f"{n} → Settings → AI access", "found": s in found,
                 "plugged": s in plugged_slugs or (self.host, port) in plugged_ports} for s, n, about, c, port, prefix in APPS]
        return sorted(rows, key=lambda r: not r["found"])


def address(url: str) -> tuple[str, int]:
    try:
        u = urlsplit(url)
        return (u.hostname or "", u.port or (443 if u.scheme == "https" else 80))
    except ValueError:
        return ("", 0)
