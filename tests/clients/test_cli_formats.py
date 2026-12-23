"""The file editors on many shapes of input: what is taken out comes back byte for byte."""

import json
import random
import sys

import pytest

from plugway.client import plugway as cli

NAMES = ["alpha", "beta", "gamma", "delta"]


def documents():
    value = {"type": "http", "url": "http://127.0.0.1:1/mcp", "headers": {"A": "b"}, "n": [1, 2.5, None, True]}
    for count in (1, 2, 4):
        data = {"before": {"keep": "é \" }"}, "mcpServers": {n: value for n in NAMES[:count]}, "after": []}
        for style in ({"indent": 2}, {"indent": 4}, {"indent": "\t"}, {}, {"separators": (",", ":")}):
            text = json.dumps(data, ensure_ascii=False, **style)
            yield text
            yield text + "\n"
        yield json.dumps(data, indent=2).replace("\n", "\r\n") + "\r\n"
    yield '{\n  "mcpServers": {\n    "alpha": {}, // first\n    "beta": {}, // second\n    "gamma": {} // third\n  }\n}\n'
    yield '{"mcpServers": {\n  // about alpha\n  "alpha": {},\n\n  /* about beta */\n  "beta": {}\n  // the end\n}}\n'
    yield '{\n  "mcpServers": {"alpha": {}, "beta": {"x": 1}}\n}\n'


@pytest.mark.parametrize("text", list(documents()))
def test_any_entries_out_and_back(text):
    names = [m.name for m in cli.Json(text).find(("mcpServers",)).members]
    pick = random.Random(len(text))
    for _ in range(12):
        chosen = [n for n in names if pick.random() < 0.6] or names[:1]
        changed, records = text, []
        for name in chosen:
            changed, record = cli.cut_member(changed, ("mcpServers",), name)
            records.append(record)
            left = cli.Json(changed).find(("mcpServers",)).value
            assert name not in left
        assert sorted(cli.Json(changed).root.value["mcpServers"]) == sorted(set(names) - set(chosen))
        for record in reversed(records):
            changed = cli.put_member(changed, ("mcpServers",), record["name"], record=record)[0]
        assert changed == text, chosen


@pytest.mark.parametrize("text", list(documents()) + ["{}", "{}\n", '{"a": 1}', '{\n  "a": 1 // x\n}\n',
                                                      '{\n  "mcpServers": {}\n}\n'])
def test_adding_keeps_the_text_valid_and_leaves_the_rest(text):
    changed, created = cli.put_member(text, ("mcpServers",), "plugway", value={"url": "u", "headers": {"k": "v"}})
    doc = cli.Json(changed)
    assert doc.root.value["mcpServers"]["plugway"] == {"url": "u", "headers": {"k": "v"}}
    before = cli.Json(text).root.value
    assert {k: v for k, v in doc.root.value.items() if k != "mcpServers"} == \
        {k: v for k, v in before.items() if k != "mcpServers"}
    if "//" not in text and "/*" not in text:
        json.loads(changed)
    for comment in ("// first", "// third", "/* about beta */", "// x"):
        assert changed.count(comment) == text.count(comment)


@pytest.mark.parametrize("text", ["{", '{"a":}', '{"a" 1}', '{"a": 1 "b": 2}', '{"a": tru}', "[1,]]", '{"a":"b\n"}',
                                  '{"a":1} x', "{" * 500])
def test_json_that_is_broken_is_refused(text):
    with pytest.raises((ValueError, RecursionError)):
        cli.Json(text)


TOML = r'''
# comment
title = "a \"quoted\" é \U0001F600"
literal = 'C:\path\n'
multi = """
first \
    joined""" # done
raw = SQ3
as is \nSQ3
ints = [1, +2, -3, 1_000, 0xff, 0o7, 0b1]
floats = [1.5, -2e3, 6.02E+23, inf]
when = 1979-05-27 07:32:00Z
day = 1979-05-27
flags = { on = true, off = false, nested = { a.b = 1 } }
dotted.key."with space" = 1
[table]
empty = []
nested = [[1], ["a"],
  # comment inside
]
[[many]]
x = 1
[[many]]
x = 2
[many.sub]
y = 3
[mcp_servers."my server"]
url = "u"
[mcp_servers."my server".tools.open]
approval_mode = "approve"
'''.replace("SQ3", "'" * 3)


def test_toml_reader_agrees_with_the_real_one():
    ours = cli.Toml(TOML).data
    assert ours["mcp_servers"]["my server"]["tools"]["open"] == {"approval_mode": "approve"}
    assert ours["literal"] == "C:\\path\\n" and ours["multi"] == "first joined"
    if sys.version_info >= (3, 11):
        import tomllib

        theirs = tomllib.loads(TOML)
        for key in theirs:
            if key not in ("when", "day"):  # dates are kept as their text
                assert ours[key] == theirs[key], key
    assert cli.Toml(TOML.replace("\n", "\r\n")).data["table"] == ours["table"]


@pytest.mark.parametrize("text", [
    "a = ", "a = 'x", 'a = "x', "a = [1, 2", "a = { x = 1", "a == 1", "[a", "a = 1 b = 2", "a = yes",
    "a = 1\na = 2", "[t]\n[t]", "a = 1\n[a]", 'a = "\\q"', "a = " + "[" * 200, "= 1",
])
def test_toml_that_is_broken_is_refused(text):
    with pytest.raises((ValueError, RecursionError)):
        cli.Toml(text)


def codex_documents():
    servers = ['[mcp_servers.alpha]\nurl = "a"\n', '[mcp_servers.beta]\ncommand = "b"\n\n[mcp_servers.beta.env]\nK = "v"\n',
               '[mcp_servers.gamma] # c\nurl = "g"\n']
    others = ['model = "m"\n', "[profiles.x]\ny = 1\n", "# closing note\n"]
    pick = random.Random(7)
    for round_ in range(40):
        blocks = pick.sample(servers, pick.randint(1, 3)) + pick.sample(others[1:], pick.randint(0, 2))
        pick.shuffle(blocks)
        if blocks[0].startswith("#"):
            blocks.reverse()
        head = others[0] if round_ % 2 else ""
        text = head + ("\n" if head else "") + "\n".join(blocks)
        yield text if round_ % 5 else text.replace("\n", "\r\n")


def test_codex_tables_out_and_back(tmp_path):
    file = cli.TomlConfig("codex", tmp_path / "config.toml")
    for text in codex_documents():
        names = [e["name"] for e in file.read(text)]
        changed, records = text, []
        for name in names:
            changed, record = file.remove(changed, {"name": name})
            records.append(record)
        assert not cli.Toml(changed).data.get("mcp_servers"), text
        for record in reversed(records):
            changed = file.restore(changed, record)
        assert cli.Toml(changed).data == cli.Toml(text).data, text
        if "[profiles.x]" not in text and "# closing" not in text:
            assert changed == text
        added = file.add(text, cli.plug_value("codex", "http://my-server:8640", "pwk_x"))[0]
        assert added.startswith(text) and cli.Toml(added).data["mcp_servers"]["plugway"]["tool_timeout_sec"] == 300


def test_a_command_with_a_masked_secret_is_still_recognised():
    app = {"slug": "files", "transport": "stdio", "command": "npx", "env_names": ["ROOT"],
           "args": ["-y", "server-x", "--api-key", "•••", "--url=https://my-server/?k=•••"]}
    item = {"transport": "stdio", "command": "/usr/local/bin/npx", "env": {"ROOT": "/srv"},
            "args": ["-y", "server-x", "--api-key", "s3cret-value", "--url=https://my-server/?k=abcdef123"]}
    assert cli.plugged_app(item, [app], "http://my-server:8950") is app
    for change in (["-y", "server-y", "--api-key", "s3cret-value", item["args"][4]], item["args"][:4],
                   [*item["args"][:4], "--url=https://other/?k=abcdef123"]):
        assert cli.plugged_app({**item, "args": change}, [app], "http://my-server:8950") is None


def test_addresses():
    assert cli.clean_url("my-server") == "http://my-server:8640"
    assert cli.clean_url("100.64.0.1:9000/app/") == "http://100.64.0.1:9000"
    assert cli.clean_url("https://plug.example.com/mcp") == "https://plug.example.com"
    for bad in ("", "ftp://x", "http://user:pw@host", "host:port"):
        with pytest.raises(cli.Fail):
            cli.clean_url(bad)
    hosts = cli.same_hosts("http://my-server.example.net:8640")
    same = cli.endpoint("http://my-server.example.net:8950/mcp", hosts)
    for url in ("http://127.0.0.1:8950/mcp", "http://my-server:8950/mcp/", "http://localhost:8950/mcp"):
        assert cli.endpoint(url, hosts) == same
    assert cli.endpoint("http://other:8950/mcp", hosts) != same
    assert cli.endpoint("http://127.0.0.1:8951/mcp", hosts) != same
    assert cli.endpoint("nonsense", hosts) is None


@pytest.mark.parametrize("text", list(documents()))
def test_entries_come_back_when_the_surroundings_changed(text):
    original = cli.Json(text).root.value
    changed, records = text, []
    for name in list(original["mcpServers"]):
        changed, record = cli.cut_member(changed, ("mcpServers",), name)
        records.append(record)
    changed = cli.put_member(changed, ("mcpServers",), "zeta", value={"mine": True})[0]
    for record in reversed(records):
        changed = cli.put_member(changed, ("mcpServers",), record["name"], record=record)[0]
    now = cli.Json(changed).root.value
    assert now["mcpServers"] == dict(original["mcpServers"], zeta={"mine": True})
    assert changed.count("//") == text.count("//") and changed.count("/*") == text.count("/*")
    if "//" not in text and "/*" not in text:
        json.loads(changed)
