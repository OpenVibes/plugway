"""scan, connect and disconnect against the five agents' real file shapes, in a fake home."""

import json
import os
import stat
import sys

import pytest

from clients_standin import AGENT, FULL

from plugway.client import plugway as cli_module

SECRETS = ["texloft-secret-111", "files-secret-222", "other-secret-333", "sk-ant-private-444",
           "ledger-secret-555", FULL, AGENT]

CLAUDE = """{
  "numStartups": 12,
  "primaryApiKey": "sk-ant-private-444",
  "tipsHistory": {"ratio": 1.50, "emoji": "\\u00e9 é"},
  "mcpServers": {
    "texloft": {
      "type": "http",
      "url": "http://127.0.0.1:9101/mcp",
      "headers": {"Authorization": "Bearer texloft-secret-111"}
    },
    "other": {
      "type": "http",
      "url": "https://mcp.example.com/mcp",
      "headers": {"X-Api-Key": "other-secret-333"}
    },
    "files": {
      "command": "/usr/local/bin/npx",
      "args": ["-y", "files-mcp"],
      "env": {"FILES_TOKEN": "files-secret-222"}
    }
  },
  "projects": {
    "/tmp/work": {
      "allowedTools": [],
      "mcpServers": {
        "texloft-here": {"type": "http", "url": "http://localhost:9101/mcp"}
      }
    }
  }
}
"""

CODEX = """# my Codex settings
model = "gpt-test"   # keep
approval_policy='on-request'
notify = [
  "say", "done",  # a list over lines
]

[mcp_servers.texloft]   # the papers
url = "http://127.0.0.1:9101/mcp"
http_headers = { "Authorization" = "Bearer texloft-secret-111" }

# keep this one
[mcp_servers.other]
url = "https://mcp.example.com/mcp"
bearer_token_env_var = "OTHER_TOKEN"

[mcp_servers.files]
command = "npx"
args = [
    "-y",
    "files-mcp",
]

[mcp_servers.files.env]
FILES_TOKEN = "files-secret-222"

[profiles.deep]
model = \"\"\"
[mcp_servers.not_a_table]
\"\"\"
"""

GEMINI = """// Gemini allows comments
{
    "theme": "dark", /* four spaces */
    "mcpServers": {
        // the papers
        "texloft": {
            "httpUrl": "http://127.0.0.1:9101/mcp",
            "headers": { "Authorization": "Bearer texloft-secret-111" }
        },
        "files": {
            "command": "npx",
            "args": ["-y", "files-mcp"]
        }, // trailing note
        "other": { "url": "https://mcp.example.com/sse" }
    }
}
"""

ANTIGRAVITY = '{\r\n\t"mcpServers": {\r\n\t\t"other": {"serverUrl": "https://mcp.example.com/mcp"},\r\n' \
    '\t\t"texloft": {\r\n\t\t\t"serverUrl": "http://127.0.0.1:9101/mcp",\r\n\t\t\t"headers": {"Authorization": ' \
    '"Bearer texloft-secret-111"}\r\n\t\t}\r\n\t}\r\n}'  # tabs, CRLF, no newline at the end

OPENCODE = """{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "texloft": {
      "type": "remote",
      "url": "http://127.0.0.1:9101/mcp",
      "headers": {"Authorization": "Bearer texloft-secret-111"},
      "enabled": true
    },
    "files": {
      "type": "local",
      "command": ["npx", "-y", "files-mcp"],
      "environment": {"FILES_TOKEN": "files-secret-222"}
    },
    "other": {"type": "remote", "url": "https://mcp.example.com/mcp"}
  }
}
"""

FIXTURES = {
    "claude-code": (".claude.json", CLAUDE),
    "codex": (".codex/config.toml", CODEX),
    "gemini": (".gemini/settings.json", GEMINI),
    "antigravity": (".gemini/config/mcp_config.json", ANTIGRAVITY),
    "opencode": (".config/opencode/opencode.json", OPENCODE),
}


def put(home, relative, text, mode=0o640):
    path = home / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    path.chmod(mode)
    return path


def servers(agent, path):
    """The MCP servers a file lists, read the way the CLI reads them (and checked by real parsers)."""
    config = cli_module.open_config(agent, path)
    assert config.error is None, config.error
    text = config.text
    if agent == "codex" and sys.version_info >= (3, 11):
        import tomllib

        assert sorted(tomllib.loads(text).get("mcp_servers", {})) == sorted(e["name"] for e in config.entries)
    elif agent in ("claude-code", "opencode"):
        json.loads(text)
    return {e["name"]: e for e in config.entries if len(e["path"]) < 3}


def login(cli, standin, key=FULL):
    cli("login", standin.url, "--key", key)


def no_secrets(cli):
    for secret in SECRETS:
        assert secret not in cli.output, secret


@pytest.mark.parametrize("agent", list(FIXTURES))
def test_round_trip_is_byte_for_byte(any_cli, standin, fake_home, agent):
    relative, original = FIXTURES[agent]
    path = put(fake_home, relative, original)
    login(any_cli, standin)

    out = any_cli("connect", agent, "--key", AGENT)
    assert "took out" in out and "added plugway" in out
    now = servers(agent, path)
    assert "texloft" not in now and "other" in now, "plugged entries go, unknown ones stay"
    assert now["plugway"]["url"] == standin.url + "/mcp"
    assert now["plugway"]["headers"] == {"Authorization": "Bearer " + AGENT}
    assert "files" not in now or agent == "antigravity"
    assert stat.S_IMODE(path.stat().st_mode) == 0o640, "the file keeps its mode"
    for backup in (fake_home / ".config/plugway/backups").iterdir():
        assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert stat.S_IMODE((fake_home / ".config/plugway/state.json").stat().st_mode) == 0o600

    connected = path.read_bytes()
    assert "already connected" in any_cli("connect", agent, "--key", AGENT)
    assert path.read_bytes() == connected, "a second run changes nothing"

    any_cli("disconnect", agent)
    assert path.read_bytes() == original.encode()
    assert "nothing to put back" in any_cli("disconnect", agent)
    no_secrets(any_cli)


def test_what_stays_as_it_was_in_codex(cli, standin, fake_home):
    path = put(fake_home, ".codex/config.toml", CODEX)
    login(cli, standin)
    cli("connect", "codex", "--key", AGENT, env={"OTHER_TOKEN": "ledger-secret-555"})
    text = path.read_text()
    head = CODEX[:CODEX.index("[mcp_servers.texloft]")]
    assert text.startswith(head), "comments, quoting and order stay"
    assert '# keep this one\n[mcp_servers.other]\nurl = "https://mcp.example.com/mcp"' in text
    assert CODEX[CODEX.index("[profiles.deep]"):] in text
    assert "[mcp_servers.files" not in text
    assert f'[mcp_servers.plugway]\nurl = "{standin.url}/mcp"\nhttp_headers = {{ Authorization = "Bearer {AGENT}" }}\n' \
        in text
    assert "tool_timeout_sec = 300" in text


def test_comments_and_indentation_stay_in_gemini(cli, standin, fake_home):
    path = put(fake_home, ".gemini/settings.json", GEMINI)
    login(cli, standin)
    cli("connect", "gemini", "--key", AGENT)
    text = path.read_text()
    for kept in ("// Gemini allows comments", "/* four spaces */", "// the papers"):
        assert kept in text
    assert "// trailing note" not in text, "a comment on an entry's own line leaves with it"
    assert '        "plugway": {\n            "httpUrl": ' in text
    path.write_text(text.replace('"dark"', '"light"'))
    cli("disconnect", "gemini")
    assert path.read_text() == GEMINI.replace('"dark"', '"light"'), "and comes back with it"


@pytest.mark.parametrize("agent", list(FIXTURES))
def test_disconnect_after_the_file_changed(cli, standin, fake_home, agent):
    relative, original = FIXTURES[agent]
    path = put(fake_home, relative, original)
    login(cli, standin)
    cli("connect", agent, "--key", AGENT)
    text = path.read_bytes().decode()
    if agent == "codex":
        text = text.replace('model = "gpt-test"', 'model = "gpt-next"')
        expected = original.replace('model = "gpt-test"', 'model = "gpt-next"')
    else:
        added = '"mine": {"command": "my-own-server"},'
        key = '"mcp": {' if agent == "opencode" else '"mcpServers": {'
        text = text.replace(key, key + added, 1)
        expected = None
    path.write_bytes(text.encode())

    cli("disconnect", agent)
    result = path.read_bytes().decode()
    if expected:
        assert result == expected
    else:
        assert "my-own-server" in result
        assert result.replace(added, "") == original
    now = servers(agent, path)
    assert "texloft" in now and "plugway" not in now
    no_secrets(cli)


def test_disconnect_keeps_an_entry_that_was_added_again(cli, standin, fake_home):
    path = put(fake_home, ".claude.json", CLAUDE)
    login(cli, standin)
    cli("connect", "claude", "--key", AGENT)
    data = json.loads(path.read_text())
    data["mcpServers"]["texloft"] = {"type": "http", "url": "http://my-server:1/mcp"}
    path.write_text(json.dumps(data, indent=2))
    out = cli("disconnect", "claude-code")
    assert "texloft is there again" in out
    now = json.loads(path.read_text())["mcpServers"]
    assert now["texloft"]["url"] == "http://my-server:1/mcp" and "files" in now and "plugway" not in now


def test_second_connect_after_more_apps_are_plugged_in(cli, standin, fake_home):
    path = put(fake_home, ".claude.json", CLAUDE)
    login(cli, standin)
    cli("connect", "claude-code", "--key", AGENT)
    standin.apps.append(dict(standin.apps[0], slug="other", url="https://mcp.example.com/mcp"))
    standin.visible.append("other")
    assert "took out other" in cli("connect", "claude-code", "--key", AGENT)
    assert list(json.loads(path.read_text())["mcpServers"]) == ["plugway"]
    cli("disconnect", "claude-code")
    assert path.read_text() == CLAUDE


def test_projects_are_only_changed_when_asked(cli, standin, fake_home):
    path = put(fake_home, ".claude.json", CLAUDE)
    login(cli, standin)
    out = cli("connect", "claude-code", "--key", AGENT)
    assert "project folders left alone (--projects" in out
    assert "texloft-here" in path.read_text()
    cli("disconnect", "claude-code")
    cli("connect", "claude-code", "--key", AGENT, "--projects")
    assert json.loads(path.read_text())["projects"]["/tmp/work"]["mcpServers"] == {}
    cli("disconnect", "claude-code")
    assert path.read_text() == CLAUDE


def test_entries_stay_when_removing_them_would_lose_something(cli, standin, fake_home):
    entries = {name: {"type": "http", "url": f"http://127.0.0.1:{port}/mcp"}
               for name, port in (("daytrail", 9102), ("ledger", 9103), ("texloft", 9101))}
    entries["files"] = {"command": "npx", "args": ["-y", "files-mcp"], "env": {"EXTRA": "other-secret-333"}}
    path = put(fake_home, ".claude.json", json.dumps({"mcpServers": entries}, indent=2))
    login(cli, standin)
    out = cli("connect", "claude-code", "--key", AGENT)
    assert "daytrail stays: Daytrail is disconnected" in out
    assert "ledger stays: this key's profile doesn't include Ledger" in out
    assert sorted(json.loads(path.read_text())["mcpServers"]) == ["daytrail", "files", "ledger", "plugway"]


def test_server_known_by_another_name(cli, standin, fake_home):
    """The server's address, loopback and this computer's name are one host when port and path match."""
    import socket

    name = socket.gethostname()
    text = json.dumps({"mcpServers": {
        "a": {"type": "http", "url": f"http://{name}:9101/mcp/"},
        "b": {"type": "http", "url": "http://localhost:9101/mcp"},
        "c": {"type": "http", "url": "http://example.com:9101/mcp"},
        "d": {"type": "http", "url": "http://127.0.0.1:9999/mcp"}}})
    path = put(fake_home, ".claude.json", text)
    login(cli, standin)
    cli("connect", "claude-code", "--key", AGENT)
    assert sorted(json.loads(path.read_text())["mcpServers"]) == ["c", "d", "plugway"]
    assert "\n" not in path.read_text(), "a file on one line stays on one line"
    cli("disconnect", "claude-code")
    assert path.read_text() == text


def test_dry_run_changes_nothing_and_hides_keys(any_cli, standin, fake_home):
    paths = {agent: put(fake_home, rel, text) for agent, (rel, text) in FIXTURES.items()}
    login(any_cli, standin)
    out = any_cli("connect", "--all", "--dry-run", "--key", AGENT)
    assert '- mcpServers.texloft: {"type": "http"' in out and "Bearer ••••" in out
    assert "+ [mcp_servers.plugway]" in out and "- [mcp_servers.files]" in out
    for agent, path in paths.items():
        assert path.read_bytes() == FIXTURES[agent][1].encode()
    assert not (fake_home / ".config/plugway/state.json").exists()
    no_secrets(any_cli)


def test_all_agents_at_once(cli, standin, fake_home):
    paths = {agent: put(fake_home, rel, text) for agent, (rel, text) in FIXTURES.items()}
    login(cli, standin)
    cli("connect", "--all", "--key", AGENT)
    for agent, path in paths.items():
        assert "plugway" in servers(agent, path), agent
    assert "no" not in cli("doctor").split("\n")[-2].split()[0], "doctor finds no problem"
    cli("disconnect", "--all")
    for agent, path in paths.items():
        assert path.read_bytes() == FIXTURES[agent][1].encode(), agent
    no_secrets(cli)


def test_missing_files(cli, standin, fake_home):
    login(cli, standin)
    assert "No agent config files found" in cli("scan")
    assert "No agent is set up" in cli("connect", "--all", "--key", AGENT, code=1)
    for agent, (relative, _) in FIXTURES.items():
        path = fake_home / relative
        cli("connect", agent, "--key", AGENT)
        assert "plugway" in servers(agent, path), agent
        assert stat.S_IMODE(path.stat().st_mode) == 0o600, "a new file with a key is private"
        cli("disconnect", agent)
        assert not path.exists(), agent


def test_empty_and_entryless_files(cli, standin, fake_home):
    login(cli, standin)
    for text in ('{\n  "theme": "x"\n}\n', '{"mcpServers": {}}', "{}", ""):
        path = put(fake_home, ".gemini/settings.json", text)
        cli("connect", "gemini", "--key", AGENT)
        assert "plugway" in servers("gemini", path), text
        cli("disconnect", "gemini")
        assert path.read_text() == text


@pytest.mark.parametrize("agent,broken", [
    ("claude-code", '{"mcpServers": {"a": }'),
    ("codex", '[mcp_servers.a]\nurl = "unfinished\n'),
    ("codex", "[mcp_servers.a]\nurl = 'x'\n[mcp_servers.a]\nurl = 'y'\n"),
    ("codex", 'mcp_servers = { a = { url = "http://127.0.0.1:9101/mcp" } }\n'),
    ("codex", 'mcp_servers.a.url = "http://127.0.0.1:9101/mcp"\n'),
    ("gemini", '{"mcpServers": {"a": {"url": "x"},}}'),
    ("opencode", '{\n  // mine\n  "mcp": {}\n}\n'),
])
def test_refuses_what_it_cannot_edit_safely(cli, standin, fake_home, agent, broken):
    path = put(fake_home, FIXTURES[agent][0], broken)
    login(cli, standin)
    out = cli("connect", agent, "--key", AGENT, code=1)
    assert "not changing" in out
    assert path.read_text() == broken


def test_unreadable_read_only_and_not_text(cli, standin, fake_home):
    if os.getuid() == 0:
        pytest.skip("root reads everything")
    path = put(fake_home, ".claude.json", CLAUDE, mode=0o000)
    login(cli, standin)
    assert "not changing ~/.claude.json" in cli("connect", "claude-code", "--key", AGENT, code=1)
    assert "can't read it" in cli("scan")
    path.chmod(0o400)
    assert "read only" in cli("connect", "claude-code", "--key", AGENT, code=1)
    path.chmod(0o600)
    path.write_bytes(b"\xff\xfe\x00")
    assert "UTF-8" in cli("connect", "claude-code", "--key", AGENT, code=1)
    assert path.read_bytes() == b"\xff\xfe\x00"


def test_opencode_with_comments_is_only_reported(cli, standin, fake_home):
    text = OPENCODE.replace('  "mcp": {', '  // servers\n  "mcp": {')
    path = put(fake_home, ".config/opencode/opencode.jsonc", text)
    login(cli, standin)
    out = cli("connect", "opencode", "--key", AGENT, code=1)
    assert "it has comments" in out and '"plugway": {"type": "remote"' in out and "<your key>" in out
    assert path.read_text() == text
    assert "texloft" in cli("scan") and standin.report["agents"][0]["entries"]
    no_secrets(cli)


def test_opencode_two_files_and_the_new_shape(cli, standin, fake_home):
    new_shape = json.dumps({"mcp": {"servers": {
        "texloft": {"type": "remote", "url": "http://127.0.0.1:9101/mcp"},
        "other": {"type": "remote", "url": "https://mcp.example.com/mcp"}}}}, indent=2)
    first = put(fake_home, ".config/opencode/opencode.json", new_shape)
    second_text = '{"mcp": {"files": {"type": "local", "command": ["npx", "-y", "files-mcp"]}}}'
    second = put(fake_home, ".config/opencode/opencode.jsonc", second_text)
    login(cli, standin)
    cli("connect", "opencode", "--key", AGENT)
    found = json.loads(first.read_text())["mcp"]["servers"]
    assert sorted(found) == ["other", "plugway"] and "enabled" not in found["plugway"]
    assert json.loads(second.read_text()) == {"mcp": {}}
    cli("disconnect", "opencode")
    assert first.read_text() == new_shape and second.read_text() == second_text


def test_antigravity_old_and_new_file(cli, standin, fake_home):
    new = put(fake_home, ".gemini/config/mcp_config.json", ANTIGRAVITY)
    old = put(fake_home, ".gemini/antigravity/mcp_config.json", ANTIGRAVITY)
    login(cli, standin)
    cli("connect", "agy", "--key", AGENT)
    for path in (new, old):
        assert "plugway" in servers("antigravity", path)
    cli("disconnect", "agy")
    assert new.read_bytes() == old.read_bytes() == ANTIGRAVITY.encode()


@pytest.mark.parametrize("agent", ["claude-code", "codex"])
def test_writes_through_a_symlink(cli, standin, fake_home, tmp_path, agent):
    relative, original = FIXTURES[agent]
    real = tmp_path / "dotfiles" / "settings"
    real.parent.mkdir()
    real.write_text(original)
    link = fake_home / relative
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(real)
    login(cli, standin)
    cli("connect", agent, "--key", AGENT)
    assert link.is_symlink() and "plugway" in real.read_text()
    cli("disconnect", agent)
    assert link.is_symlink() and real.read_text() == original
    assert [p.name for p in real.parent.iterdir()] == ["settings"], "no temporary files left behind"


def test_saved_key_needs_a_yes_and_agent_key_takes_nothing_out(cli, standin, fake_home):
    path = put(fake_home, ".claude.json", CLAUDE)
    login(cli, standin)
    assert "--yes" in cli("connect", "claude-code", code=1)
    cli("connect", "claude-code", "--yes")
    assert json.loads(path.read_text())["mcpServers"]["plugway"]["headers"]["Authorization"] == "Bearer " + FULL
    cli("disconnect", "claude-code")
    login(cli, standin, AGENT)
    out = cli("connect", "claude-code", "--key", "-", stdin=AGENT + "\n")
    assert "none were taken out" in out
    assert sorted(json.loads(path.read_text())["mcpServers"]) == ["files", "other", "plugway", "texloft"]
    assert "doesn't accept" in cli("connect", "claude-code", "--key", "pwk_wrong", code=1)
    assert "doesn't look like" in cli("connect", "claude-code", "--key", "nonsense", code=1)
    no_secrets(cli)


def test_a_new_key_replaces_the_old_entry_and_disconnect_restores_what_was_there(cli, standin, fake_home):
    original = '{\n  "mcpServers": {\n    "plugway": {"type": "http", "url": "http://my-server:8640/mcp"}\n  }\n}\n'
    path = put(fake_home, ".claude.json", original)
    login(cli, standin)
    assert "replaced the old plugway entry" in cli("connect", "claude-code", "--key", AGENT)
    cli("connect", "claude-code", "--key", FULL)
    assert FULL in path.read_text()
    cli("disconnect", "claude-code")
    assert path.read_text() == original

    cli("connect", "claude-code", "--key", AGENT)
    path.write_text(path.read_text().replace("{\n", '{\n  "x": 1,\n', 1))
    cli("disconnect", "claude-code")
    assert path.read_text() == original.replace("{\n", '{\n  "x": 1,\n', 1)


def test_scan_reports_what_it_found(old_cli, standin, fake_home):
    for agent, (relative, text) in FIXTURES.items():
        put(fake_home, relative, text)
    login(old_cli, standin)
    out = old_cli("scan", env={"OTHER_TOKEN": "ledger-secret-555"})
    assert "plugged in (texloft)" in out and "not plugged in" in out
    report = standin.report
    assert report["os"] in ("macos", "linux") and report["name"]
    by_agent = {a["agent"]: a for a in report["agents"]}
    assert sorted(by_agent) == sorted(FIXTURES)
    assert by_agent["claude-code"]["path"] == "~/.claude.json"
    claude = {e["name"]: e for e in by_agent["claude-code"]["entries"]}
    assert claude["texloft"]["auth"] == "bearer" and claude["texloft"]["key"] == "texloft-secret-111"
    assert claude["other"]["auth"] == "header" and claude["other"]["header_name"] == "X-Api-Key"
    assert claude["files"]["transport"] == "stdio" and claude["files"]["env"] == {"FILES_TOKEN": "files-secret-222"}
    assert claude["texloft-here"]["project"] == "/tmp/work"
    codex = {e["name"]: e for e in by_agent["codex"]["entries"]}
    assert codex["other"]["key"] == "ledger-secret-555"
    assert {e["name"]: e["transport"] for e in by_agent["gemini"]["entries"]}["other"] == "sse"
    no_secrets(old_cli)


def test_scan_never_passes_a_placeholder_on_as_a_value(cli, standin, fake_home):
    put(fake_home, ".claude.json", json.dumps({"mcpServers": {
        "a": {"type": "http", "url": "http://my-server:1/mcp", "headers": {"Authorization": "Bearer ${NOT_SET}"}},
        "b": {"command": "x", "env": {"T": "${NOT_SET}", "U": "${NOT_SET:-fallback}", "V": "plain"}}}}))
    login(cli, standin)
    cli("scan")
    a, b = standin.report["agents"][0]["entries"]
    assert a["key"] == "" and not a["has_key"] and "NOT_SET" in a["why"]
    assert b["env"] == {"U": "fallback", "V": "plain"}


def test_scan_without_sending(cli, standin, fake_home):
    put(fake_home, ".claude.json", CLAUDE)
    login(cli, standin)
    assert "Nothing was sent (--no-send)" in cli("scan", "--no-send")
    login(cli, standin, AGENT)
    assert "needs a full key" in cli("scan")
    assert standin.report is None
    no_secrets(cli)


def test_secrets_in_odd_places_are_hidden():
    shown = json.dumps(cli_module.hide({
        "url": "https://me:pa55word@example.com/mcp/a1b2c3d4e5f6a7b8c9d0e1f2a3b4?token=abc123",
        "args": ["mcp-remote", "--header", "Authorization: Bearer zzz999", "--api-key=qqq888", "--token", "rrr777",
                 "sk-live-sss666"],
        "apiKey": "ttt555", "oauth": {"clientSecret": "uuu444"}, "bearer_token_env_var": "MY_TOKEN"}))
    for secret in ("pa55word", "a1b2c3d4", "abc123", "zzz999", "qqq888", "rrr777", "sss666", "ttt555", "uuu444"):
        assert secret not in shown, secret
    assert "MY_TOKEN" in shown and "mcp-remote" in shown


def test_a_config_that_links_to_the_other_one_is_handled_once(cli, standin, fake_home):
    """Antigravity may keep one of its two files as a link to the other."""
    real = put(fake_home, ".gemini/config/mcp_config.json", ANTIGRAVITY)
    link = fake_home / ".gemini/antigravity/mcp_config.json"
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(real)
    login(cli, standin)
    out = cli("connect", "agy", "--key", AGENT)
    assert "nothing changed" not in out and out.count("added plugway") == 1
    assert link.is_symlink() and "plugway" in servers("antigravity", real)
    cli("disconnect", "agy")
    assert link.is_symlink() and real.read_bytes() == ANTIGRAVITY.encode()
