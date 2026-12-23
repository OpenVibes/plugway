"""Trying a link to another app. Changing one is part of the settings."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter

from .api import C
from .deps import Who

router = APIRouter(tags=["settings"])


@router.post("/settings/links/{link}/test")
async def test(link: Literal["pingmail", "webyard"], c: C, who: Who) -> dict[str, Any]:
    return await c.links.test(link)
