"""What people do most, by mouse and by keyboard."""

import re


def test_sign_in(visit, see):
    page = visit(start="signin")
    page.get_by_label("Email").fill("demo@example.com")
    page.get_by_label("Password").fill("wrong-password")
    page.keyboard.press("Enter")
    see(page.get_by_role("alert")).not_to_be_empty()
    page.get_by_label("Password").fill("demo-password-1")
    page.keyboard.press("Enter")
    see(page.locator(".board .cell").first).to_be_visible()


def test_first_account_needs_ten_characters(visit, see):
    page = visit(start="new")
    see(page.get_by_text("At least 10 characters.")).to_be_visible()
    page.get_by_label("Email").fill("maya@example.com")
    page.get_by_label("Password").fill("nine-char")
    page.get_by_role("button", name="Make the account").click()
    assert page.get_by_label("Password").evaluate("e => e.validity.tooShort")
    page.get_by_label("Password").fill("ten-chars-")
    page.get_by_role("button", name="Make the account").click()
    see(page.get_by_role("heading", name="Nothing is plugged in yet.")).to_be_visible()


def test_switch_an_app_with_the_space_bar(visit, see, power):
    page = visit()
    rocker = power(page, "Chores")
    see(rocker).to_have_attribute("aria-checked", "false")
    rocker.focus()
    page.keyboard.press("Space")
    # It tips at once and says that it is waiting; the server confirms later.
    assert rocker.get_attribute("aria-checked") == "true"
    assert rocker.get_attribute("aria-busy") == "true"
    see(rocker).to_have_attribute("aria-busy", "false")
    see(rocker).to_have_attribute("aria-checked", "true")
    see(page.locator('.board .cell:has-text("Chores") .sock')).to_have_attribute("data-state", "asleep")


def test_a_refused_switch_tips_back_and_says_why(visit, see, power):
    page = visit()
    rocker = power(page, "Library")
    page.evaluate("import('/app/dev/mock.js').then(({ db }) => { db.apps = db.apps.filter((a) => a.slug !== 'library'); })")
    rocker.click()
    see(page.locator(".toast.bad")).not_to_be_empty()
    see(rocker).to_have_attribute("aria-checked", "true")
    see(rocker).to_have_attribute("aria-busy", "false")


def test_an_app_nothing_can_stop_is_hidden_with_one_click(visit, see, power):
    page = visit()
    rocker = power(page, "Library")
    rocker.click()
    see(page.locator('[data-slug="library"] .state')).to_have_text("Hidden from agents")
    see(rocker).to_have_attribute("aria-checked", "false")
    rocker.click()
    see(rocker).to_have_attribute("aria-checked", "true")
    see(page.locator(".toast")).to_have_count(0)


def test_an_app_used_elsewhere_asks_before_its_server_stops(visit, see):
    page = visit("#/app/ledger")
    modes = page.locator(".modes")
    modes.locator("[data-value=off]").click()
    see(page.get_by_role("dialog").last).to_contain_text("used outside your agents")
    page.keyboard.press("Escape")
    see(modes.locator("[data-value=always] input")).to_be_checked()
    modes.locator("[data-value=off]").click()
    page.get_by_role("button", name="Stop it").click()
    see(page.locator(".state-line")).to_contain_text("Its server is stopped")


def settled(page, see):
    """Nothing is left over from the moves: no dialog, no pushed neighbours, and the focus is back on the tile."""
    see(page.locator("dialog[open]")).to_have_count(0)
    see(page.locator(".board .is-open")).to_have_count(0)
    see(page).to_have_url(re.compile("#/$"))
    see(page.locator(".board .cell a").first).to_be_focused()
    assert page.evaluate("[...document.querySelectorAll('.board .cell')].every((c) => !c.style.translate)")


def test_open_and_close_a_tile_five_times_fast_by_keyboard(visit, see):
    page = visit()
    page.locator(".board .cell a").first.focus()
    for _ in range(5):
        page.keyboard.press("Enter")
        see(page).to_have_url(re.compile("#/app/recipes$"))
        page.wait_for_timeout(60)
        page.keyboard.press("Escape")
        see(page).to_have_url(re.compile("#/$"))
        page.wait_for_timeout(40)
    settled(page, see)
    page.keyboard.press("Enter")
    see(page.get_by_role("dialog").get_by_role("heading", name="Recipes", exact=True)).to_be_visible()


def test_open_and_close_a_tile_five_times_fast_by_mouse(visit, see):
    page = visit()
    box = page.locator(".board .cell a").first.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    for _ in range(5):
        page.mouse.click(x, y)
        page.wait_for_timeout(90)
        page.keyboard.press("Escape")
        page.wait_for_timeout(70)
    settled(page, see)
    page.mouse.click(x, y)
    see(page.get_by_role("dialog").get_by_role("heading", name="Recipes", exact=True)).to_be_visible()


def test_an_open_tile_follows_the_address(visit, see):
    page = visit()
    page.locator(".board .cell a").first.click()
    see(page.get_by_role("dialog", name="Recipes")).to_be_visible()
    page.go_back()
    see(page.locator("dialog[open]")).to_have_count(0)
    page.go_forward()
    see(page.get_by_role("dialog", name="Recipes")).to_be_visible()
    page.keyboard.press("ArrowRight")
    see(page.get_by_role("dialog", name="Garden")).to_be_visible()
    page.reload()
    see(page.get_by_role("heading", name="Garden", exact=True)).to_be_visible()


def test_reduced_motion_opens_at_once(visit, see):
    page = visit(reduced_motion="reduce")
    page.locator(".board .cell a").first.click()
    see(page.get_by_role("dialog", name="Recipes")).to_be_visible()
    assert page.locator(".opened.moving").count() == 0
    page.keyboard.press("Escape")
    see(page.locator("dialog[open]")).to_have_count(0)


def test_answer_approvals_with_the_keyboard(visit, see):
    page = visit("#/approvals")
    cards = page.locator(".approval")
    see(cards).to_have_count(2)
    see(cards.first).to_be_focused()
    second = cards.nth(1).get_attribute("data-id")
    page.keyboard.press("a")
    see(cards).to_have_count(1)
    see(cards.first).to_have_attribute("data-id", second)
    see(cards.first).to_be_focused()
    page.keyboard.press("d")
    see(page.get_by_text("Nothing needs you.")).to_be_visible()
    see(page.locator(".past li", has_text="Denied").first).to_contain_text("codex 0.52 wanted to wake Workbench")


def test_an_approval_key_never_answers_without_a_chosen_card(visit, see):
    page = visit("#/approvals")
    cards = page.locator(".approval")
    see(cards.first).to_be_focused()
    page.evaluate("document.activeElement.blur()")
    page.keyboard.press("a")
    see(cards.first).to_be_focused()
    see(cards).to_have_count(2)


def test_change_a_policy(visit, see):
    page = visit("#/tools?q=add_recipe")
    row = page.locator(".tools tbody tr")
    see(row).to_have_count(1)
    row.get_by_text("Block", exact=True).click()
    see(row.get_by_role("radio", name="Block")).to_be_checked()
    page.goto(page.url.split("#")[0] + "#/app/recipes")
    tool = page.locator('.tool-row[data-ref="recipes.add_recipe"]')
    see(tool.get_by_role("radio", name="Block")).to_be_checked()
    policy = page.evaluate("import('/app/api.js').then((a) => a.get('/tools?q=add_recipe')).then((r) => r.tools[0])")
    assert (policy["policy"], policy["policy_from"]) == ("block", "profile")


def test_make_a_key(visit, see):
    page = visit("#/agents")
    page.get_by_role("button", name="New key").click()
    page.get_by_role("textbox", name=re.compile("^Name")).fill("Codex on my desktop")
    page.get_by_role("button", name="Make the key").click()
    dialog = page.get_by_role("dialog")
    token = dialog.locator(".code pre").first.inner_text()
    assert token.startswith("pwk_")
    origin = page.evaluate("location.origin")
    command = f'claude mcp add --transport http -s user plugway {origin}/mcp --header "Authorization: Bearer {token}"'
    see(dialog).to_contain_text(command)
    texts = {}
    for agent in ("Codex", "Gemini CLI", "Antigravity", "OpenCode"):
        dialog.get_by_text(agent, exact=True).click()
        texts[agent] = dialog.locator(".setup .code pre").first.inner_text()
        assert f"{origin}/mcp" in texts[agent] and token in texts[agent]
    assert "[mcp_servers.plugway]" in texts["Codex"] and "http_headers" in texts["Codex"]
    assert "serverUrl" in texts["Antigravity"]
    page.get_by_role("button", name="Done").click()
    see(page.locator(".rows").get_by_text("Codex on my desktop")).to_be_visible()
    see(page.locator("dialog")).to_have_count(0)
    assert token not in page.content()


def test_edit_instructions(visit, see):
    page = visit("#/instructions")
    area = page.get_by_label("Your standing instructions")
    save = page.get_by_role("button", name="Save", exact=True)
    see(save).to_be_disabled()
    area.fill("word " * 301)
    see(save).to_be_disabled()
    area.fill("Always answer in French.")
    see(page.locator(".paper")).to_contain_text("Always answer in French.")
    save.click()
    see(page.locator(".toast")).to_contain_text("Saved")
    see(save).to_be_disabled()


def test_drag_an_app_onto_a_set(visit, see):
    page = visit("#/sets")
    first = page.locator(".set").first
    see(first.locator(".plug")).to_have_count(3)
    page.locator(".tray .plug", has_text="Weather").drag_to(first)
    see(first.locator(".plug")).to_have_count(4)


def test_jump_to_an_app(visit, see):
    page = visit("#/log")
    page.keyboard.press("ControlOrMeta+k")
    page.keyboard.type("rec")
    groups = page.locator(".jump-group").all_inner_texts()
    assert len(groups) == len(set(groups))
    page.keyboard.press("Enter")
    see(page.get_by_role("heading", name="Recipes", exact=True)).to_be_visible()


def test_the_line_at_the_top_when_the_server_is_away(visit, see):
    page = visit()
    see(page.locator("#offline")).to_be_hidden()
    page.evaluate("window.mockAway = true; import('/app/store.js').then((s) => s.retryNow())")
    see(page.locator("#offline")).to_contain_text("Can't reach Plugway")
    page.evaluate("window.mockAway = false")
    page.get_by_role("button", name="Try now").click()
    see(page.locator("#offline")).to_be_hidden()
