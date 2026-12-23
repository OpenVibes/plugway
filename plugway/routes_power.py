"""What the power helper can switch, and which app uses it."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from .api import C
from .deps import Who
from .helper import HelperGone
from .wire import AppError

router = APIRouter(tags=["power"])


@router.get("/power/units")
async def units(c: C, who: Who) -> dict[str, Any]:
    try:
        found = await c.control.helper.units()
    except AppError as e:
        return {"connected": False, "error": e.why if isinstance(e, HelperGone) else e.detail, "units": []}
    used = {a["unit"]: a["slug"] for a in c.apps.all() if a["unit"]}
    return {"connected": True, "error": None,
            "units": [{"id": u["id"], "name": str(u.get("name") or u["id"]), "kind": str(u.get("kind") or ""),
                       "state": str(u.get("state") or "unknown"), "app": used.get(u["id"])} for u in found]}
