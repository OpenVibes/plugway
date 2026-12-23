"""Takes the README's pictures (1440×900 at 2x) from a freshly started demo. The two approvals in it lapse after two hours.

    PLUGWAY_DEMO_TICK=0 plugway demo --port 8645
    python docs/screenshots/shoot.py http://127.0.0.1:8645
"""

import sys
from pathlib import Path

from playwright.sync_api import Browser, Page, sync_playwright

OUT = Path(__file__).parent
PAGES = {"sockets": "#/", "app": "#/app/recipes", "tools": "#/tools", "agents": "#/agents", "profile": "#/agents/profile/1", "approvals": "#/approvals",
         "log": "#/log", "sets": "#/sets", "instructions": "#/instructions"}


def open_page(browser: Browser, base: str, theme: str) -> Page:
    page = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2, color_scheme=theme).new_page()
    page.goto(f"{base}/app/")
    page.get_by_label("Email").fill("demo@example.com")
    page.get_by_label("Password").fill("demo-password-1")
    page.keyboard.press("Enter")
    page.locator(".board .cell").first.wait_for()
    return page


def shoot(page: Page, base: str, name: str, hash_: str) -> None:
    page.goto("about:blank")
    page.goto(f"{base}/app/{hash_}")
    page.locator("main h1").first.wait_for()
    page.wait_for_timeout(1500)
    page.screenshot(path=OUT / f"{name}.png")
    print(name)


def main(base: str) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        dark = open_page(browser, base, "dark")
        dark.goto(f"{base}/app/#/sets")
        dinner = dark.get_by_role("switch", name="Dinner, power")
        if dinner.get_attribute("aria-checked") != "true":
            dinner.click()
        dark.locator('[role=switch][aria-label="Dinner, power"][aria-busy=false][aria-checked=true]').wait_for()
        for name, hash_ in PAGES.items():
            shoot(dark, base, name, hash_)
        shoot(open_page(browser, base, "light"), base, "sockets-light", "#/")
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/"))
