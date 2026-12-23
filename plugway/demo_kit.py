"""Small pieces the demo's made-up MCP servers share."""

from __future__ import annotations

import struct
import zlib
from typing import Any, Iterable

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

READ = ToolAnnotations(readOnlyHint=True)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False)
DANGER = ToolAnnotations(readOnlyHint=False, destructiveHint=True)


def server(name: str, guide: str) -> FastMCP:
    return FastMCP(name, instructions=guide, log_level="ERROR")


def rows(items: Iterable[Any], empty: str = "Nothing found.") -> str:
    return "\n".join(f"- {i}" for i in items) or empty


def has(text: str, *fields: Any) -> bool:
    """Whether every word of `text` is somewhere in the fields."""
    whole = " ".join(str(f) for f in fields).lower()
    return all(w in whole for w in text.lower().split())


def pick(items: dict[str, Any], name: str, what: str) -> Any:
    """The item with this name; an error that names the choices otherwise."""
    for k, v in items.items():
        if k.lower() == name.strip().lower():
            return v
    raise ValueError(f"There is no {what} called {name}. There are: {', '.join(list(items)[:8])}.")


def sunset(width: int = 240, height: int = 160) -> bytes:
    """A PNG of an evening sky over a hill, drawn without an image library."""
    lines = bytearray()
    for y in range(height):
        lines.append(0)
        for x in range(width):
            hill = height * 0.72 - 18 * (1 - ((x - width * 0.35) / (width * 0.5)) ** 2)
            sun = (x - width * 0.66) ** 2 + (y - height * 0.52) ** 2 < 20 ** 2
            t = y / height
            lines += bytes((52, 74, 66)) if y > hill else bytes((255, 214, 120)) if sun else bytes(
                (int(70 + 175 * t), int(60 + 90 * t), int(120 - 20 * t)))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(lines), 9)) + chunk(b"IEND", b""))
