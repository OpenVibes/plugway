"""The mock answers with exactly the fields of CONTRACT.md, and the sources keep their promises."""

import re

from web_kit import APP

APP_FIELDS = """id slug name about color transport url auth header_name has_key key_tail command args env_names state state_since
error latency_ms mode wake_rule idle_minutes held sleeps_at wake_ms power outside_use outside_note note tools tokens_direct
refreshed_at last_call_at calls_24h errors_24h builtin"""
TOOL = """app name ref title description args kind tokens policy policy_from pinned calls_30d errors_30d last_called_at"""
PROFILE = "id name is_default mode apps set_id read_only wake pins keys policies tokens"
CALL = "id at agent key app tool ref args ms chars status message note"
APPROVAL = """id kind status app tool args reason agent key profile created_at expires_at decided_at decided_by decision used"""

# path → {where in the answer: its fields}; "[]" is the first item of a list.
SHAPES = {
    "/auth/state": {"": "needs_owner registration_open version"},
    "/auth/me": {"user": "id email name role created_at"},
    "/keys": {"": "keys", "keys.[]": "id name scope profile_id profile_name prefix created_at last_used_at last_agent calls_24h"},
    "/apps": {"": "apps totals", "apps.[]": APP_FIELDS, "apps.[].power": "kind unit can",
              "totals": "apps on asleep off down disconnected tools tokens_direct tokens_through"},
    "/apps/recipes": {"": "app guide tools", "app": APP_FIELDS, "tools.[]": TOOL, "tools.[].args.[]": "name type required description"},
    "/trash": {"": "apps"},
    "/catalog": {"": "apps", "apps.[]": "slug name about color url key_prefix key_where found plugged"},
    "/power/units": {"": "connected error units", "units.[]": "id name kind state app"},
    "/tools": {"": "tools total", "tools.[]": TOOL},
    "/profiles": {"": "profiles", "profiles.[]": PROFILE, "profiles.[].tokens": "instructions tools total direct"},
    "/profiles/1/preview": {"": "instructions tools tokens", "tools.[]": "name description tokens", "tokens": "instructions tools total direct"},
    "/instructions": {"": "text words tokens limit_words updated_at"},
    "/sets": {"": "sets", "sets.[]": "id name apps on on_since idle_minutes last_call_at ends_at"},
    "/approvals?status=pending": {"": "approvals pending", "approvals.[]": APPROVAL, "approvals.[].app": "slug name color",
                                  "approvals.[].profile": "id name", "approvals.[].key": "id name"},
    "/calls": {"": "calls next_before", "calls.[]": CALL},
    "/usage?days=30": {"": "days tools never failing apps agents saved_tokens sessions", "days.[]": "date calls errors",
                       "tools.[]": "ref calls errors avg_ms", "never.[]": "ref tokens", "failing.[]": "ref errors last_error",
                       "apps.[]": "slug calls errors avg_ms", "agents.[]": "name calls"},
    "/activity": {"": "items next_before", "items.[]": "id at who via text app undoable undone"},
    "/import": {"": "machines", "machines.[]": "id name os seen_at agents", "machines.[].agents.[]": "agent path state entries",
                "machines.[].agents.[].entries.[]": "name transport url command has_key status app"},
    "/settings": {"": "answer_limit ask_wait_s call_timeout_s wake_timeout_s log_days public_url timezone version helper tray links",
                  "helper": "connected error units", "tray": "connected error", "links": "pingmail webyard", "links.pingmail": "url has_key on error"},
}


def pick(data, where: str):
    for step in filter(None, where.split(".")):
        data = data[0] if step == "[]" else data[step]
    return data


def test_mock_answers_have_the_contracts_fields(visit):
    page = visit()
    answers = page.evaluate(
        "async (paths) => { const api = await import('/app/api.js'); return Promise.all(paths.map((p) => api.get(p))); }", list(SHAPES))
    wrong = []
    for (path, shapes), answer in zip(SHAPES.items(), answers, strict=True):
        for where, fields in shapes.items():
            got, want = set(pick(answer, where)), set(fields.split())
            if got != want:
                wrong.append(f"{path} {where}: missing {sorted(want - got)}, extra {sorted(got - want)}")
    assert not wrong, "\n".join(wrong)


def test_the_mock_needs_this_computer(chrome, site):
    """Under any other host name ?mock=1 does nothing: the page asks the real API."""
    context = chrome.new_context()
    page = context.new_page()
    asked: list[str] = []

    def forward(route):
        path = route.request.url.split("plugway.example", 1)[1]
        asked.append(path)
        route.fulfill(response=route.fetch(url=site.removesuffix("/app/") + path))

    page.route("http://plugway.example/**", forward)
    page.goto("http://plugway.example/app/?mock=1")
    page.get_by_role("button", name="Try again").wait_for(timeout=6000)
    context.close()
    assert "/api/v1/auth/me" in asked
    assert not [path for path in asked if "/dev/" in path]


def sources(suffix: str) -> dict[str, str]:
    return {str(p.relative_to(APP)): p.read_text() for p in APP.rglob(f"*{suffix}")}


def test_sources_never_build_html_from_text():
    banned = re.compile(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|srcdoc")
    assert not [name for name, text in sources(".js").items() if banned.search(text)]


def test_everything_is_vendored():
    outside = re.compile(r"(?:src|href)=[\"']https?:|from [\"']https?:|import\([\"']https?:|url\([\"']?https?:")
    texts = sources(".js") | sources(".css") | sources(".html")
    assert not [name for name, text in texts.items() if outside.search(text)]


def test_the_password_rule_is_one_number():
    text = "\n".join(sources(".js").values())
    assert set(re.findall(r"[Aa]t least (\d+) characters", text)) <= {"10"}
    assert "PASSWORD_MIN = 10" in text
