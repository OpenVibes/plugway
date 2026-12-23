"""What agents see: the definitions of Plugway's own tools, and the apps' tools as they are listed next to them.

The six definitions are part of the contract and stay under 1,000 tokens together."""

from __future__ import annotations

import re
from hashlib import sha256
from typing import Any

from .apps import Tool
from .tokens import tool_tokens

MAX_NAME = 64
READS = {"readOnlyHint": True}


def _def(name: str, description: str, props: dict[str, Any] | None = None, required: list[str] | None = None,
         hints: dict[str, Any] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": props or {}}
    if required:
        schema["required"] = required
    return {"name": name, "description": description, "inputSchema": schema, "annotations": hints or READS}


STR, NUM = {"type": "string"}, {"type": "integer"}
STRS = {"type": "array", "items": STR}

APPS = _def("apps", "List the user's apps: what each is for and whether it is on.")
REQUEST_APPS = _def("request_apps", "Switch on the apps a task needs, all at once. Optional: calling a tool also wakes its app.",
                    {"apps": STRS, "reason": {**STR, "description": "Shown to the user"},
                     "wait": {**NUM, "description": "Seconds to wait until they are on, at most 120"}}, ["apps", "reason"])
FIND = _def("find_tools", "Find tools by what they do. Returns app.tool(arguments), * marks required ones.",
            {"query": {**STR, "description": "A few plain words, e.g. 'search my notes'"}, "app": STR, "limit": NUM}, ["query"])
DESCRIBE = _def("describe_tools", "Read the full description and JSON Schema of up to 10 tools.",
                {"tools": {**STRS, "description": "e.g. paperloft.search_notes"}}, ["tools"])
CALL = _def("call", "Run a tool of an app. An answer that starts with NOT DONE: means nothing happened; tell the user so.",
            {"tool": {**STR, "description": "app.tool"}, "arguments": {"type": "object"},
             "reason": {**STR, "description": "Why, in a few words. The user sees it when asked for permission"},
             "more": {**STR, "description": "Handle of the next part of a long answer; leave the rest out"}},
            hints={"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True})
GUIDE = _def("app_guide", "Read how an app wants to be used, before working with it at length.", {"app": STR}, ["app"])
MORE = _def("more", "Read the next part of a long answer.", {"handle": STR}, ["handle"])

COMPACT = [APPS, REQUEST_APPS, FIND, DESCRIBE, CALL, GUIDE]
DIRECT = [APPS, REQUEST_APPS, GUIDE, MORE]
OWN = {d["name"]: d for d in (*COMPACT, MORE)}


def listed_name(tool: Tool) -> str:
    """app__tool, at most 64 characters of those every client accepts."""
    full = f"{tool.app}__{tool.name}"
    name = re.sub(r"[^A-Za-z0-9_-]", "_", full)
    if name == full and len(name) <= MAX_NAME:
        return name
    return f"{name[:MAX_NAME - 7]}_{sha256(full.encode()).hexdigest()[:6]}"


def listed(tool: Tool, policy: str) -> dict[str, Any]:
    about = tool.description.strip() or tool.title
    if policy == "ask":
        about = f"{about}\n(asks the person first)".strip()
    schema = tool.schema if tool.schema.get("type") == "object" else {**tool.schema, "type": "object"}
    hints = {"readOnlyHint": True} if tool.kind == "read" else {"readOnlyHint": False, "destructiveHint": tool.kind == "danger"}
    return {"name": listed_name(tool), "description": about, "inputSchema": schema, "annotations": hints}


def def_tokens(d: dict[str, Any]) -> int:
    """Counted like the apps' own tools, so "through Plugway" and "directly" can be compared."""
    return tool_tokens(d["name"], d["description"], d["inputSchema"])
