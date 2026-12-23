"""Answers that are too long for one go are cut at a line end; the rest is kept half an hour for the key that asked."""

from __future__ import annotations

import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable

KEEP_S = 1800.0
MOST_CHARS = 64_000_000


@dataclass(slots=True)
class Kept:
    key_id: int
    app_id: int
    tool: str
    text: str
    ends: list[int]             # where each part ends
    at: float


def cut_points(text: str, limit: int) -> list[int]:
    ends, start = [], 0
    while len(text) - start > limit:
        line = text.rfind("\n", start + limit // 2, start + limit)
        start = line + 1 if line >= 0 else start + limit
        ends.append(start)
    return [*ends, len(text)]


class Answers:
    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self.clock = clock
        self._kept: OrderedDict[str, Kept] = OrderedDict()

    def first(self, key_id: int, app_id: int, tool: str, text: str, limit: int, how: str) -> str:
        """The text itself, or its first part and how to get the next. `how` is the call, with {} for the handle."""
        if len(text) <= limit:
            return text
        self._drop_old()
        name = "m_" + secrets.token_hex(4)
        self._kept[name] = Kept(key_id, app_id, tool, text, cut_points(text, limit), self.clock())
        while len(self._kept) > 1 and sum(len(k.text) for k in self._kept.values()) > MOST_CHARS:
            self._kept.popitem(last=False)
        end = self._kept[name].ends[0]
        return f"{text[:end].rstrip()}\n[cut: {end:,} of {len(text):,} characters. Next part: {how.format(f'{name}.2')}]"

    def find(self, key_id: int, handle: str) -> tuple[Kept, int] | None:
        """(what is kept, part number) when this handle exists and belongs to the key. Asking twice gives the same part."""
        self._drop_old()
        name, _, part = handle.strip().partition(".")
        kept = self._kept.get(name)
        n = int(part) if part.isdecimal() and len(part) < 9 else 0 if part else 2
        return (kept, n) if kept and kept.key_id == key_id and 1 <= n <= len(kept.ends) else None

    @staticmethod
    def part(kept: Kept, n: int, handle: str, how: str) -> str:
        start, end = (kept.ends[n - 2] if n > 1 else 0), kept.ends[n - 1]
        more = f"Next part: {how.format(handle.strip().partition('.')[0] + f'.{n + 1}')}" if n < len(kept.ends) else "This was the last part."
        return f"{kept.text[start:end].rstrip()}\n[characters {start + 1:,} to {end:,} of {len(kept.text):,}. {more}]"

    def _drop_old(self) -> None:
        t = self.clock()
        for name in [n for n, k in self._kept.items() if t - k.at > KEEP_S]:
            del self._kept[name]
