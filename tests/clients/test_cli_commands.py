"""The everyday commands against the stand-in server."""

import json
import signal
import stat
import subprocess
import sys
import time

from clients_standin import AGENT, FULL, PASSWORD, READ, SESSION
from cli_kit import CLI


def saved(home):
    path = home / ".config/plugway/cli.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    return json.loads(path.read_text())


def test_login_with_a_key_of_each_scope(cli, standin, fake_home):
    for key, scope in ((FULL, "full"), (AGENT, "agent"), (READ, "read")):
        cli("login", standin.url + "/app/", "--key", key)
        assert saved(fake_home) == {"server": standin.url, "key": key, "scope": scope}
    assert "doesn't accept" in cli("login", standin.url, "--key", "pwk_nope", code=1)
    assert saved(fake_home)["key"] == READ
    assert "--key" in cli("login", standin.url, code=1)
    assert "Can't reach Plugway" in cli("login", "http://127.0.0.1:1", "--key", FULL, code=1)
    assert FULL not in cli.output and AGENT not in cli.output


def test_login_with_a_password_makes_a_key_and_signs_out(old_cli, standin, fake_home):
    old_cli("login", standin.url, "--email", "you@example.com", stdin=PASSWORD + "\n")
    assert saved(fake_home)["key"] == FULL
    paths = [r[1] for r in standin.requests]
    assert paths.index("/api/v1/keys") < paths.index("/api/v1/auth/logout")
    assert SESSION not in json.dumps(saved(fake_home)) and PASSWORD not in old_cli.output
    assert "Wrong email or password" in old_cli("login", standin.url, "--email", "you@example.com", stdin="no\n", code=1)


def test_tools(any_cli, standin):
    any_cli("login", standin.url, "--key", AGENT)
    assert "- texloft (asleep" in any_cli("apps")
    assert 'find_tools {"app": "texloft", "limit": 3, "query": "build the paper"}' in \
        any_cli("find", "build", "the", "paper", "--app", "texloft", "--limit", "3")
    assert 'describe_tools {"tools": ["texloft.build", "texloft.log"]}' in \
        any_cli("describe", "texloft.build", "texloft.log")
    assert 'call {"arguments": {"q": 1}, "reason": "asked", "tool": "texloft.build"}' in \
        any_cli("call", "texloft.build", '{"q": 1}', "--reason", "asked")
    assert '"arguments": {}' in any_cli("call", "texloft.build")
    assert '"q": 2' in any_cli("call", "texloft.build", "-", stdin='{"q": 2}')
    assert 'call {"more": "m_4f2a"}' in any_cli("call", "--more", "m_4f2a")
    assert "FAILED: Texloft is down" in any_cli("call", "texloft.fail", code=1)
    assert "NOT DONE: waiting" in any_cli("call", "texloft.ask", code=3)
    assert "[image: image/png, 2 KB, not shown here]" in any_cli("call", "texloft.picture")
    assert "one JSON object" in any_cli("call", "texloft.build", "[1]", code=1)
    assert "one JSON object" in any_cli("call", "texloft.build", "{", code=1)


def test_what_each_kind_of_key_can_do(cli, standin):
    assert "plugway login" in cli("status", code=1)
    cli("login", standin.url, "--key", AGENT)
    for command in (("wake", "texloft"), ("set", "Paper", "on"), ("log",)):
        assert "only apps, find, describe and call" in cli(*command, code=1)
    assert "agent" in cli("status")
    cli("login", standin.url, "--key", READ)
    assert "read only" in cli("apps", code=1) and "read only" in cli("sleep", "texloft", code=1)
    assert "2 approvals" in cli("status")


def test_status_switches_and_sets(any_cli, standin):
    any_cli("login", standin.url, "--key", FULL)
    out = any_cli("status")
    assert "Plugway 0.1.0" in out and "4: 1 on, 3 asleep" in out and "2 approvals" in out and FULL not in out
    assert "Texloft is waking." in any_cli("wake", "texloft")
    assert "Texloft is asleep." in any_cli("sleep", "texloft")
    assert "--confirm" in any_cli("sleep", "scanner", code=1)
    assert "Scanner is asleep." in any_cli("sleep", "scanner", "--confirm")
    assert "Paper is on: texloft" in any_cli("set", "paper", "on")
    assert ("POST", "/api/v1/sets/4/switch", {"on": True}) in standin.requests
    assert "Sets: Paper" in any_cli("set", "Nope", "off", code=1)


def call(id_, status, message=None):
    return {"id": id_, "at": "2026-12-23T10:00:00Z", "agent": "codex 1.0", "ref": "texloft.build", "status": status,
            "ms": 1200, "args": '{"doc": 1}', "message": message, "note": None}


def test_log(cli, standin):
    cli("login", standin.url, "--key", FULL)
    assert "No calls yet" in cli("log")
    standin.calls = [call(2, "error", "it broke"), call(1, "ok")]
    lines = cli("log", "-n", "5", "--app", "texloft").strip().split("\n")
    assert " ok  1.2 s" in lines[0] and "it broke" in lines[1]


def test_log_follow(fake_home, standin, cli):
    cli("login", standin.url, "--key", FULL)
    standin.calls = [call(1, "waiting")]
    # A suite that runs in the background hands down that Ctrl-C is ignored, so it is switched on again first.
    start = ("import runpy, signal, sys; signal.signal(signal.SIGINT, signal.default_int_handler); sys.argv = sys.argv[1:]; "
             "runpy.run_path(sys.argv[0], run_name='__main__')")
    process = subprocess.Popen([sys.executable, "-u", "-c", start, str(CLI), "log", "-f", "--every", "0.05"], text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               env={"HOME": str(fake_home), "PATH": "/usr/bin:/bin"})
    try:
        assert "waiting" in process.stdout.readline()
        standin.calls = [call(2, "ok"), call(1, "refused")]
        assert "refused" in process.stdout.readline()
        assert " ok " in process.stdout.readline()
        time.sleep(0.15)
        process.send_signal(signal.SIGINT)
        rest, errors = process.communicate(timeout=10)
        assert rest == "" and "Traceback" not in errors and process.returncode == 130
    finally:
        if process.poll() is None:
            process.kill()


def test_doctor(cli, standin, fake_home):
    assert "not signed in" in cli("doctor", code=1)
    cli("login", standin.url, "--key", FULL)
    cli("connect", "claude-code", "--key", AGENT)
    out = cli("doctor")
    assert "connected, the key works" in out and "0 problems." in out and AGENT not in out
    path = fake_home / ".claude.json"
    path.write_text(path.read_text().replace(AGENT, "pwk_revoked"))
    assert "the key is refused" in cli("doctor", code=1)
    path.write_text("{}")
    assert "entry is gone" in cli("doctor", code=1)
    (fake_home / ".config/plugway/cli.json").chmod(0o644)
    assert "readable only by you" in cli("doctor", code=1)


def test_a_broken_config_is_one_sentence(cli, standin, fake_home):
    folder = fake_home / ".config/plugway"
    folder.mkdir(parents=True)
    (folder / "cli.json").write_text("{")
    assert cli("status", code=1).startswith("Can't read ~/.config/plugway/cli.json")
    (folder / "cli.json").unlink()
    assert "Unknown agent vim" in cli("connect", "vim", "--server", "my-server", "--key", AGENT, code=1)
    assert "Name the agents" in cli("disconnect", code=1)
    cli("frobnicate", code=2)
