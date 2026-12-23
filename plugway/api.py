"""What every routes_*.py file shares. Such a file only has to exist and define `router`; app.py finds it."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, Query, Request
from pydantic import BaseModel, ConfigDict

from .actor import Actor
from .apps import for_key
from .core import Core


def core(request: Request) -> Core:
    return request.app.state.core


C = Annotated[Core, Depends(core)]
Before = Annotated[int | None, Query(ge=1)]
Limit = Annotated[int, Query(ge=1, le=200)]


class Body(BaseModel):
    """A request body. A misspelt field is an error, not silence."""

    model_config = ConfigDict(extra="forbid")

    def given(self) -> dict[str, Any]:
        """Only the fields that were sent."""
        return self.model_dump(exclude_unset=True)


def app_for(c: Core, app: dict[str, Any], who: Actor, counts: dict[int, tuple[int, int]] | None = None) -> dict[str, Any]:
    out = c.apps.out(app, counts)
    return out if who.person else for_key(out)
