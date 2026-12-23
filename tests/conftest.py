"""The fixtures of harness.py, and Chrome for the browser tests. Tests import helpers from harness.py: `conftest` alone is
ambiguous, as each folder has one."""

import pytest

from harness import clock, fakes, notes, quick_hashing, site  # noqa: F401


# One browser per test file, not per session: Playwright's loop would get in the way of async tests in the same worker.
@pytest.fixture(scope="module")
def chrome():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome")
        except playwright.Error as error:
            pytest.skip(f"Chrome can't be started: {str(error).splitlines()[0]}")
        yield browser
        browser.close()
