"""Telling whether two addresses lead to the same place, although one says 127.0.0.1 and the other the server's name."""

from __future__ import annotations

import re
import socket
from typing import Iterable
from urllib.parse import urlsplit

import httpx

from .db import Invalid

LOOPBACK = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}
Place = tuple[str, int, str, str]


def checked(url: str) -> str:
    """An address as a person typed it, or Invalid with what is wrong with it."""
    url = url.strip()
    if not url:
        return ""
    if not url.isprintable() or " " in url:
        raise Invalid("The address has a space or a hidden character in it. Type it again.")
    try:
        u = urlsplit(url)
        fine = u.scheme in ("http", "https") and bool(u.hostname) and u.port != 0 and bool(httpx.URL(url).host)
    except (ValueError, httpx.InvalidURL):
        raise Invalid("That isn't a whole address. It looks like http://my-server:8950/mcp.") from None
    if not fine:
        raise Invalid("The address must start with http:// or https://.")
    return url


def host_of(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def server_names(*others: str) -> frozenset[str]:
    """Every name that means the server itself: loopback, its own name, and `others` (names or addresses it is reached by)."""
    names = {*LOOPBACK, socket.gethostname().lower(), *(o.lower() for o in others if o)}
    for name in list(names):
        if not re.fullmatch(r"[\d.]+|.*:.*", name):         # an address has no short form
            names |= {name.split(".")[0], f"{name.split('.')[0]}.local"}
    return frozenset(names)


def place(url: str, here: Iterable[str]) -> Place | None:
    """(host, port, path, query) in a form that can be compared. Every name in `here` is the same host."""
    try:
        u = urlsplit(url)
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        return None
    if not u.hostname:
        return None
    host = u.hostname.lower()
    return "server" if host in here else host, port, u.path.rstrip("/"), u.query
