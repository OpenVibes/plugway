"""Text and JSON from outside (apps, agents) made harmless before anything else sees them: whole characters, numbers JSON
knows, no line breaks or hidden characters where one line is expected."""

from __future__ import annotations

import json
import math
import re
from typing import Any

DEEPEST = 100               # levels; what writes JSON gives up not far beyond
HALVES = re.compile("[\ud800-\udfff]")          # half a character, left by programs that cut UTF-16 text
_MAY_HOLD_HALVES = re.compile(rb"\\u[dD][89a-fA-F]")


def _number(text: str) -> float | None:
    value = float(text)
    return value if math.isfinite(value) else None


def whole(value: Any, depth: int = 0) -> Any:
    """The same value without halves of characters. Raises ValueError when it is nested too deeply to work with."""
    if isinstance(value, str):
        return HALVES.sub("\ufffd", value)
    if depth > DEEPEST:
        raise ValueError("nested too deeply")
    if isinstance(value, dict):
        return {whole(k): whole(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [whole(v, depth + 1) for v in value]
    return value


def loads(text: bytes | bytearray | str) -> Any:
    """JSON that can be stored and sent on as it is. Raises ValueError for everything else; NaN and Infinity become null."""
    try:
        got = json.loads(text, parse_float=_number, parse_constant=lambda _: None)
    except RecursionError:
        raise ValueError("nested too deeply") from None
    raw = text.encode("utf-8", "surrogatepass") if isinstance(text, str) else text
    return whole(got) if _MAY_HOLD_HALVES.search(raw) else got


def as_line(text: Any, limit: int = 0) -> str:
    """One line without control, invisible or direction-changing characters."""
    line = "".join(c for c in " ".join(str(text or "").split()) if c.isprintable())
    return line if not limit or len(line) <= limit else line[:limit - 1] + "…"


def in_plain_sight(value: Any, limit: int) -> str:
    """Arguments for a person to judge: hidden characters are written out, and a last line says when something is cut."""
    text = json.dumps(value, ensure_ascii=False, indent=2)
    shown = "".join(c if c == "\n" or c.isprintable() else c.encode("unicode_escape").decode() for c in text)
    if len(shown) <= limit:
        return shown
    note = "\n[cut: {} more characters]"
    keep = limit - len(note) - 12
    return shown[:keep] + note.format(f"{len(shown) - keep:,}")
