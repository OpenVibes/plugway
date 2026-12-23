"""The journeys that matter most, in a real Chrome against the real server, with an agent on the other side of it.
Skipped where Playwright or Chrome is missing."""

from __future__ import annotations

import json
import re
import subprocess
import sys

import pytest

from e2e_kit import DEMO_EMAIL, DEMO_PASSWORD, ROOT, Agent, app_on_a_port, free_ports, open_page, plugway, wait_for
from fake_mcp import NOTES, FakeApp

sync_api = pytest.importorskip("playwright.sync_api")
see = sync_api.expect


@pytest.fixture(scope="module")
def demo(chrome, tmp_path_factory):
    """The demo without its made-up agents, and a signed-in browser."""
    port = free_ports()
    base = f"http://127.0.0.1:{port}"
    with plugway("demo", "--port", str(port), home=tmp_path_factory.mktemp("home"), PLUGWAY_DEMO_TICK="0") as process:
        wait_for(base, process)
        key = next(line.split()[-1] for line in process.stdout if "Key:" in line)
        page = open_page(chrome, [])
        page.goto(f"{base}/app/")
        sign_in(page)
        state = page.context.storage_state()
        page.context.close()
        yield base, key, state


@pytest.fixture
def page(demo, chrome):
    base, _, state = demo
    problems: list[str] = []
    page = open_page(chrome, problems, state)
    page.goto(f"{base}/app/")
    see(page.locator(".board .cell").first).to_be_visible()
    yield page
    page.context.close()
    assert not problems, "\n".join(problems)


@pytest.fixture
def agent(demo):
    base, key, _ = demo
    agent = Agent(base, key)
    yield agent
    agent.close()


def sign_in(page) -> None:
    page.get_by_label("Email").fill(DEMO_EMAIL)
    page.get_by_label("Password").fill(DEMO_PASSWORD)
    page.keyboard.press("Enter")
    see(page.locator(".board .cell").first).to_be_visible()


def go(page, hash_: str) -> None:
    page.goto(page.url.split("#")[0] + hash_)


def state_of(page, slug: str):
    return page.locator(f".board [data-slug={slug}] .state")


def switch(page, name: str):
    return page.get_by_role("switch", name=re.compile(f"^{name}, "))


def dialog(page):
    return page.get_by_role("dialog")


def toast(page, text: str) -> None:
    see(page.locator("#toasts")).to_contain_text(text)


def test_a_new_plugway_from_the_first_account_to_the_first_call(chrome, tmp_path):
    port = free_ports()
    base, home = f"http://127.0.0.1:{port}", tmp_path / "home"
    home.mkdir()
    notes = FakeApp("notes", NOTES, key="nk-1")
    notes.answers["search_notes"] = lambda args: f"Found {args['query']}."
    problems: list[str] = []

    def cli(*args: str) -> str:
        done = subprocess.run([sys.executable, str(ROOT / "plugway/client/plugway.py"), *args], env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
                              capture_output=True, text=True, timeout=30)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    with (app_on_a_port(notes) as address,
          plugway("serve", home=home, PLUGWAY_DATA=str(tmp_path / "data"), PLUGWAY_BIND="127.0.0.1", PLUGWAY_PORT=str(port),
                  PLUGWAY_TRAY="off", PLUGWAY_POWER="off") as process):
        wait_for(base, process)
        config = home / ".claude.json"
        before = json.dumps({"theme": "dark", "mcpServers": {"notes": {"type": "http", "url": address, "headers": {"Authorization": "Bearer nk-1"}}}}, indent=2)
        config.write_text(before)
        page = open_page(chrome, problems)
        page.goto(f"{base}/app/")
        page.get_by_label("Email").fill("maya@example.com")
        page.get_by_label("Password").fill("correct-horse-9")
        page.get_by_role("button", name="Make the account").click()
        see(page.locator(".steps li")).to_have_count(3)

        page.locator(".steps a", has_text="Make a key").click()
        dialog(page).get_by_label("Name").fill("Laptop")
        dialog(page).get_by_label("What it may do").select_option("full")
        dialog(page).get_by_role("button", name="Make the key").click()
        key = dialog(page).locator("pre").first.inner_text()
        dialog(page).get_by_role("button", name="Done").click()

        cli("login", base, "--key", key)
        assert "not plugged in" in cli("scan")
        go(page, "#/import")
        page.get_by_role("checkbox", name="notes from Claude Code").check()
        page.get_by_role("button", name="Plug in 1").click()
        toast(page, "Plugged in: Notes.")

        go(page, "#/")
        see(state_of(page, "notes")).to_contain_text("On")
        see(page.locator(".steps li.done")).to_have_count(2)
        cli("connect", "claude-code", "--yes")
        entry = json.loads(config.read_text())["mcpServers"]["plugway"]
        agent = Agent(base, entry["headers"]["Authorization"].split()[1])
        assert agent.call("notes.search_notes", query="soup") == "Found soup."
        agent.close()
        see(page.locator(".steps")).to_be_hidden()
        cli("disconnect", "claude-code")
        assert config.read_text() == before
        page.context.close()
    assert not problems, "\n".join(problems)


def test_signing_in_and_out(demo, chrome):
    page = open_page(chrome, [])
    page.goto(f"{demo[0]}/app/#/sets")
    page.get_by_label("Email").fill(DEMO_EMAIL)
    page.get_by_label("Password").fill("not-the-password")
    page.keyboard.press("Enter")
    see(page.get_by_role("alert")).not_to_be_empty()
    page.get_by_label("Password").fill(DEMO_PASSWORD)
    page.keyboard.press("Enter")
    see(page.get_by_role("heading", name="Sets")).to_be_visible()
    page.get_by_role("button", name="Account menu").click()
    page.get_by_role("button", name="Sign out").click()
    see(page.get_by_label("Password")).to_be_visible()
    page.reload()
    see(page.get_by_label("Password")).to_be_visible()
    page.context.close()


def test_an_agent_wakes_an_app_and_the_switches_decide(page, agent):
    see(state_of(page, "recipes")).to_have_text("Asleep")
    assert "lentil soup" in agent.call("recipes.search_recipes", query="lentil")
    see(state_of(page, "recipes")).to_contain_text("On")

    go(page, "#/app/recipes")
    page.locator(".modes [data-value=off]").click()
    see(page.locator(".state-line")).to_contain_text("Off")
    assert agent.call("recipes.search_recipes", query="lentil").startswith("NOT DONE: ")
    page.locator(".modes [data-value=on_demand]").click()
    see(page.locator(".state-line")).to_contain_text(re.compile("asleep", re.I))
    assert "lentil soup" in agent.call("recipes.search_recipes", query="lentil")


def test_the_switch_hides_an_app_and_leaves_its_server_running(page, agent):
    """Also for an app Plugway can't start or stop: the switch is about agents, not about the server."""
    unlinked = page.request.patch(page.url.split("/app/")[0] + "/api/v1/apps/trips", data={"unit": ""}, headers={"X-Plugway": "1"})
    assert unlinked.json()["app"]["power"]["can"] is False
    go(page, "#/app/trips")
    see(page.locator(".app-view")).to_contain_text("Its server runs all the time.")
    see(page.locator(".modes")).to_be_hidden()
    page.keyboard.press("Escape")
    see(page.locator("dialog[open]")).to_have_count(0)
    for slug, name in (("photos", "Photos"), ("trips", "Trips")):
        switch(page, name).click()
        see(state_of(page, slug)).to_have_text("Hidden from agents")
        see(switch(page, name)).to_have_attribute("aria-checked", "false")
        assert slug not in agent.do("apps")
        switch(page, name).click()
        see(switch(page, name)).to_have_attribute("aria-checked", "true")
        see(state_of(page, slug)).to_contain_text("On")
        assert slug in agent.do("apps")
    see(page.locator("#toasts .bad")).to_have_count(0)


def test_the_switch_brings_back_an_app_whose_server_was_stopped(page, agent):
    see(switch(page, "Library")).to_have_attribute("aria-checked", "false")
    switch(page, "Library").click()
    see(state_of(page, "library")).to_contain_text("On")
    assert not agent.call("library.search_books", query="Ines").startswith("NOT DONE")


def test_an_app_on_demand_is_woken_and_put_to_sleep_by_hand(page, agent):
    go(page, "#/app/garden")
    see(page.locator(".app-head").get_by_role("switch")).to_have_attribute("aria-checked", "true")
    for button, state in (("Wake it", "You woke it"), ("Let it sleep", "Asleep")):
        page.locator(".demand").get_by_role("button", name=button).click()
        see(page.locator(".state-line")).to_contain_text(state)
    see(page.locator(".app-head").get_by_role("switch")).to_have_attribute("aria-checked", "true")


def test_an_app_used_elsewhere_warns_before_its_server_stops(page, agent):
    go(page, "#/app/photos")
    page.locator(".modes [data-value=off]").click()
    see(dialog(page).last).to_contain_text("outside")
    dialog(page).last.get_by_role("button", name="Hide it from agents instead").click()
    see(page.locator(".state-line")).to_contain_text("Hidden from agents")
    see(page.locator(".modes")).to_be_hidden()
    assert "photos" not in agent.do("apps")
    page.locator(".app-head").get_by_role("switch").click()
    see(page.locator(".state-line")).to_contain_text("On")
    assert "photos" in agent.do("apps")


def test_plug_in_by_address_unplug_and_undo(page, agent):
    with app_on_a_port(FakeApp("scores", NOTES, key="sk-2", guide="Sheet music, sorted.")) as address:
        page.get_by_role("button", name="Plug in an app").click()
        dialog(page).locator("label", has_text="By address").click()
        dialog(page).get_by_role("textbox", name="Address").fill(address)
        secret = dialog(page).get_by_role("textbox", name="Key")
        secret.fill("wrong")
        dialog(page).get_by_role("button", name="Test").click()
        see(dialog(page).locator(".result")).to_contain_text("refused the key")
        secret.fill("sk-2")
        dialog(page).get_by_role("button", name="Test").click()
        see(dialog(page).locator(".result")).to_contain_text("scores: 4 tools")
        dialog(page).get_by_role("button", name="Plug in", exact=True).click()
        see(page.get_by_role("heading", name="scores")).to_be_visible()
        assert "scores" in agent.do("apps")

        page.get_by_role("button", name="Unplug…").click()
        dialog(page).get_by_role("button", name="Unplug", exact=True).click()
        toast(page, "unplugged")
        assert "scores" not in agent.do("apps")
        go(page, "#/trash")
        page.locator(".trash-row", has_text="scores").get_by_role("button", name="Plug back in").click()
        toast(page, "again")
        assert agent.call("scores.read_note", id="1") == "read_note ran"


def test_a_blocked_tool_is_refused_and_logged(page, agent):
    go(page, "#/tools?q=garden.log_watering")
    row = page.locator("tr", has_text="log_watering")
    row.locator("label", has_text="Block").click()
    see(row.get_by_role("radio", name="Block")).to_be_checked()
    see(row.locator("[aria-busy=true]")).to_have_count(0)
    go(page, "#/log")
    see(page.locator(".calls li").first).to_be_visible()
    assert agent.call("garden.log_watering", bed="Herbs").startswith("NOT DONE: ")
    newest = page.locator(".calls li").first
    see(newest).to_contain_text("garden.log_watering")
    see(newest).to_contain_text("Refused")
    newest.locator(".call-head").click()
    see(newest).to_contain_text('"bed": "Herbs"')


def test_an_agent_waits_for_an_answer(page, agent):
    go(page, "#/approvals")
    see(page.locator(".approval").first).to_be_visible()
    waiting = agent.begin("ledger.delete_transaction", "It is there twice", id=2)
    card = page.locator(".approval", has_text="delete_transaction")
    see(card).to_contain_text("It is there twice")
    card.get_by_role("button", name="Allow once").click()
    assert not waiting.result(20).startswith("NOT DONE")
    see(card).to_have_count(0)

    waiting = agent.begin("ledger.delete_transaction", "And this one", id=3)
    see(card).to_contain_text("And this one")
    card.focus()
    page.keyboard.press("d")
    assert waiting.result(20).startswith("NOT DONE: ")
    see(page.locator(".past li").first).to_contain_text("Denied")


def test_a_set_is_made_and_switched(page, agent):
    go(page, "#/sets")
    page.get_by_role("button", name="New set").click()
    dialog(page).get_by_label("Name").fill("Reading")
    dialog(page).locator(".pick", has_text="Library").click()
    dialog(page).get_by_role("button", name="Make the set").click()
    card = page.get_by_label("Reading", exact=True)
    see(card.locator(".plug")).to_have_count(1)
    page.locator(".tray .plug", has_text="Weather").drag_to(card)
    see(card.locator(".plug")).to_have_count(2)
    switch(page, "Reading").click()
    see(switch(page, "Reading")).to_have_attribute("aria-checked", "true")
    go(page, "#/")
    see(state_of(page, "library")).to_contain_text("On")
    assert not agent.call("library.search_books", query="Ines").startswith("NOT DONE")
    go(page, "#/sets")
    switch(page, "Reading").click()
    see(switch(page, "Reading")).to_have_attribute("aria-checked", "false")


def test_a_read_only_key_from_making_to_revoking(demo, page):
    go(page, "#/agents")
    page.get_by_role("button", name="New key").click()
    dialog(page).get_by_label("Name").fill("Guest")
    dialog(page).get_by_label("Profile").select_option("Look, don't touch")
    dialog(page).get_by_role("button", name="Make the key").click()
    key = dialog(page).locator("pre").first.inner_text()
    see(dialog(page).locator("pre").nth(1)).to_contain_text(key)
    dialog(page).get_by_role("button", name="Done").click()
    guest = Agent(demo[0], key, "gemini-cli")
    assert not guest.call("chores.list_chores").startswith(("NOT DONE", "FAILED"))
    assert guest.call("chores.add_chore", title="Sweep").startswith("NOT DONE: ")

    page.locator(".row-link", has_text="Guest").click()
    page.get_by_role("button", name="Revoke").click()
    dialog(page).get_by_role("button", name="Revoke", exact=True).click()
    toast(page, "Revoked")
    assert guest.http.post("/mcp", json={"jsonrpc": "2.0", "id": 9, "method": "ping"}).status_code == 401
    guest.close()


def test_instructions_reach_agents_and_can_be_undone(demo, page):
    base, key, _ = demo

    def told() -> bool:
        agent = Agent(base, key)
        agent.close()
        return "Say please." in agent.start["instructions"]

    go(page, "#/instructions")
    text = page.get_by_label("Your standing instructions")
    see(text).not_to_be_empty()
    text.fill("Say please.")
    see(page.locator(".paper")).to_contain_text("Say please.")
    page.get_by_role("button", name="Save").first.click()
    toast(page, "Saved")
    assert told()
    go(page, "#/activity")
    page.locator("li", has_text=re.compile("instructions")).first.get_by_role("button", name="Undo").click()
    toast(page, "Undone")
    assert not told()
