"""Who is doing something, and the one rule about what only a person may do."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from .db import Forbidden, NeedsPerson


@dataclass(frozen=True)
class Actor:
    name: str
    via: str                                # web | phone | mail | mcp | cli | plugway
    person: bool = False                    # signed in to the web or phone app
    yes: bool = False                       # a person allowed exactly this
    user_id: int | None = None
    session_id: int | None = None
    key: dict[str, Any] | None = None       # the row of the key that is used

    def need_person(self, what: str, askable: bool = False) -> None:
        """Raises unless a person does this. `askable`: an agent's call may turn into an approval instead."""
        if self.person or (askable and self.yes):
            return
        raise (NeedsPerson if askable else Forbidden)(f"Only a person signed in to Plugway can {what}, not a key.")

    def allowed(self) -> "Actor":
        return replace(self, yes=True)
