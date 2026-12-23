"""What a tool does to the world: read, write or danger. From its own hints; without them, from its name."""

from __future__ import annotations

import re
from typing import Any

READ = {"list", "get", "search", "read", "find", "show", "lookup", "query", "compare", "count", "describe", "fetch", "view", "browse",
        "who", "whoami", "what", "status", "stats", "overview", "health", "check", "recent", "summarize", "summary", "info", "usage",
        "explain", "preview", "history", "today", "current", "inspect", "suggest", "ping", "help"}
DANGER = {"delete", "remove", "trash", "purge", "reset", "revoke", "destroy", "drop", "wipe", "erase", "clear", "uninstall", "format",
          "kill", "terminate", "truncate", "forget"}
READ_END = {"status", "stats", "info", "overview", "usage", "list", "history", "summary"}
# a reader's name that goes on with one of these does more than read: get_or_create, find_and_replace
WRITE = {"create", "replace", "update", "set", "write", "send", "add", "save", "run", "edit", "move", "rename", "upload"}


def split_name(name: str) -> list[str]:
    """list_recentNotes → [list, recent, notes]"""
    spaced = re.sub(r"([a-z0-9])([A-Z])|([A-Z]+)([A-Z][a-z])", r"\1\3 \2\4", name)
    return [w for w in re.split(r"[^A-Za-z0-9]+", spaced.lower()) if w]


def kind_of(name: str, annotations: dict[str, Any] | None = None) -> str:
    hints = annotations if isinstance(annotations, dict) else {}
    if hints.get("readOnlyHint") is True:
        return "read"
    if hints.get("destructiveHint") is True:
        return "danger"
    parts = split_name(name)
    if DANGER & set(parts):
        return "danger" if hints.get("destructiveHint") is not False else "write"
    if hints.get("readOnlyHint") is False or hints.get("destructiveHint") is False:
        return "write"
    if parts and (parts[0] in READ or parts[-1] in READ_END) and not WRITE & set(parts):
        return "read"
    return "write"
