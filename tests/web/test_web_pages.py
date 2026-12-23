"""Every page loads without errors and fits a small phone."""

import pytest

PAGES = {
    "sockets": "#/", "app": "#/app/recipes", "app down": "#/app/postbox", "sets": "#/sets", "tools": "#/tools",
    "agents": "#/agents", "key": "#/agents/key/1", "profile": "#/agents/profile/2", "approvals": "#/approvals",
    "log": "#/log", "usage": "#/log/usage", "instructions": "#/instructions", "import": "#/import",
    "activity": "#/activity", "settings": "#/settings", "trash": "#/trash", "plug in": "#/?plug=1",
}
FITS = "document.documentElement.scrollWidth <= innerWidth"


@pytest.mark.parametrize("name", PAGES)
def test_page_loads_and_fits(visit, see, name):
    page = visit(PAGES[name], width=360, height=780)
    see(page.locator("main h1, main .headline").first).to_be_visible()
    see(page.locator("main .loading:visible")).to_have_count(0)
    page.wait_for_timeout(200)
    assert page.get_by_role("button", name="Try again").count() == 0
    assert page.evaluate(FITS), "scrolls sideways at 360 px"
    page.set_viewport_size({"width": 1600, "height": 900})
    assert page.evaluate(FITS), "scrolls sideways at 1600 px"


@pytest.mark.parametrize("start", ["signin", "new", "empty"])
def test_the_first_pages_fit(visit, see, start):
    page = visit(start=start, width=360, height=780)
    see(page.locator("main h1").first).to_be_visible()
    assert page.evaluate(FITS)


def test_an_unknown_page_goes_home(visit, see):
    page = visit("#/nowhere")
    see(page.locator(".board")).to_be_visible()


def test_server_text_is_never_html(visit, see):
    page = visit()
    evil = "<img src=x onerror=window.hit=1><b>bold</b>"
    page.evaluate("(note) => import('/app/api.js').then((a) => a.patch('/apps/recipes', { name: note, about: note, note }))", evil)
    see(page.locator(".board")).to_contain_text(evil)
    page.goto(page.url.split("#")[0] + "#/app/recipes")
    see(page.locator(".app-title h1")).to_have_text(evil)
    assert page.evaluate("window.hit === undefined && !document.querySelector('main img, main b img')")


def test_theme_is_kept(visit, see):
    page = visit("#/settings", color_scheme="dark")
    root = page.locator("html")
    see(root).to_have_attribute("data-theme", "dark")
    page.get_by_text("Light", exact=True).click()
    see(root).to_have_attribute("data-theme", "light")
    page.reload()
    see(root).to_have_attribute("data-theme", "light")
