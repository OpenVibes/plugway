"""Token estimates. Four characters are counted as one token, the same rule everywhere, so numbers can be compared."""

from __future__ import annotations

from typing import Any

from .db import jdump


def tokens(value: Any) -> int:
    text = value if isinstance(value, str) else jdump(value)
    return -(-len(text) // 4)


def words(text: str) -> int:
    return len(text.split())


def tool_tokens(name: str, description: str, schema: dict[str, Any]) -> int:
    """What one tool costs an agent that has it loaded directly."""
    return tokens({"name": name, "description": description, "inputSchema": schema})
