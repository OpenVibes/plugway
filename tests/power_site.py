"""A Plugway with a power helper: the fixtures `helper`, `site` and `notes`, and how tests let time pass."""

from __future__ import annotations

from pathlib import Path
from typing import Any, AsyncIterator

import pytest

from fake_helper import FakeHelper, until
from fake_mcp import FakeApp, Fakes, short_dir
from harness import Clock, Site, running

MIN = 60


@pytest.fixture
async def helper(fakes: Fakes) -> AsyncIterator[FakeHelper]:
    with short_dir() as folder:
        h = await FakeHelper(fakes, Path(folder) / "power.sock").listen()
        yield h
        await h.gone()


@pytest.fixture
async def site(tmp_path: Path, fakes: Fakes, clock: Clock, helper: FakeHelper) -> AsyncIterator[Site]:
    async with running(tmp_path / "data", fakes, clock, power=str(helper.path)) as s:
        await s.sign_up()
        s.core.control.unit_every_s = 0.03
        s.core.prefs.values["ask_wait_s"] = 0
        yield s


@pytest.fixture
async def notes(site: Site, fakes: Fakes, helper: FakeHelper) -> FakeApp:
    return await plug(site, helper, fakes.add("notes"))


async def plug(site: Site, helper: FakeHelper, fake: FakeApp, **fields: Any) -> FakeApp:
    helper.set(fake, True)
    await site.plug(fake, unit=f"compose:{fake.name}", **fields)
    return fake


def row(site: Site, name: str = "notes") -> dict[str, Any]:
    return site.core.apps.get(name)


async def quiet(site: Site, minutes: float = 16) -> None:
    """Time passes, and every stop it leads to has ended."""
    site.clock.ahead += minutes * MIN
    site.core.control.tick()
    await until(lambda: not site.core.control.stopping)
