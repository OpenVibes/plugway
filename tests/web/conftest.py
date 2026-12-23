"""The web app in a real Chrome, against its own mock. Skipped where Playwright or Chrome is missing."""

from __future__ import annotations

import importlib.util
import re
import threading
from collections.abc import Callable, Iterator

import pytest

from web_kit import APP


def _serve():
    spec = importlib.util.spec_from_file_location("plugway_dev_serve", APP / "dev" / "serve.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.make_server(0)


@pytest.fixture(scope="module")
def site() -> Iterator[str]:
    server = _serve()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/app/"
    server.shutdown()
    server.server_close()


@pytest.fixture
def visit(chrome, site) -> Iterator[Callable]:
    """visit("#/sets") opens the app there. Any error on the page fails the test when it ends."""
    contexts = []
    problems: list[str] = []

    def go(hash_: str = "#/", *, start: str = "", tick: bool = False, width: int = 1280, height: int = 860, **options):
        context = chrome.new_context(viewport={"width": width, "height": height}, **options)
        contexts.append(context)
        page = context.new_page()
        page.set_default_timeout(6000)
        page.on("pageerror", lambda e: problems.append(f"{page.url}: {e}"))
        page.on("console", lambda m: m.type in ("error", "warning") and problems.append(f"{page.url}: {m.text}"))
        query = "?mock=1" + ("" if tick else "&tick=0") + (f"&start={start}" if start else "")
        page.goto(f"{site}{query}{hash_}")
        page.locator("main > *").first.wait_for()
        return page

    yield go
    for context in contexts:
        context.close()
    assert not problems, "\n".join(problems)


@pytest.fixture
def see():
    sync_api = pytest.importorskip("playwright.sync_api")
    return sync_api.expect


def power(page, name: str):
    return page.get_by_role("switch", name=re.compile(f"^{name}, "))


@pytest.fixture(name="power")
def power_of():
    return power
