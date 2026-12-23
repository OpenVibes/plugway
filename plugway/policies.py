"""Allow, ask or block: the rule for one tool in one profile."""

from __future__ import annotations

from typing import Any

from .apps import Tool
from .db import DB

ORDER = {"allow": 0, "ask": 1, "block": 2}
DEFAULT = {"read": "allow", "write": "allow", "danger": "ask"}


class Policies:
    def __init__(self, db: DB) -> None:
        self.db = db
        self.builtin: dict[str, Tool] = {}          # the management tools, filled in by manage.py
        self.rules: dict[tuple[int, int, str], str] = {}
        self.reload()

    def reload(self) -> None:
        self.rules = {(r["profile_id"], r["app_id"], r["tool"]): r["policy"] for r in self.db.q("SELECT * FROM policies")}

    def rule(self, profile_id: int, tool: Tool) -> str | None:
        """What a person set for this tool, or None for the default."""
        return self.rules.get((profile_id, tool.app_id, tool.name))

    def of(self, profile: dict[str, Any], tool: Tool) -> tuple[str, str]:
        """(policy, where it comes from: default | profile)"""
        if profile["read_only"] and tool.kind != "read":
            return "block", "profile"
        rule = self.rule(profile["id"], tool)
        return (rule, "profile") if rule else (DEFAULT[tool.kind], "default")

    def loosens(self, profile: dict[str, Any], tool: Tool, new: str | None) -> bool:
        plain = {**profile, "read_only": 0}         # a rule behind "read only" counts as soon as that is switched off
        return ORDER[new or DEFAULT[tool.kind]] < ORDER[self.of(plain, tool)[0]]

    def set(self, profile_id: int, tool: Tool, policy: str | None) -> None:
        where = (profile_id, tool.app_id, tool.name)
        if policy is None:
            self.db.x("DELETE FROM policies WHERE profile_id=? AND app_id=? AND tool=?", where)
            self.rules.pop(where, None)
            return
        self.db.x("INSERT INTO policies(profile_id, app_id, tool, policy) VALUES(?,?,?,?) "
                  "ON CONFLICT(profile_id, app_id, tool) DO UPDATE SET policy=excluded.policy", (*where, policy))
        self.rules[where] = policy
