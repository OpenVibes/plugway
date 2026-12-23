"""What can be checked about server/ without Docker."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

SERVER = Path(__file__).resolve().parents[1] / "server"
yaml = pytest.importorskip("yaml")


def compose() -> dict[str, Any]:
    return yaml.safe_load((SERVER / "docker-compose.yml").read_text())


def test_the_tray_gets_nothing_of_plugway() -> None:
    api, tray = compose()["services"]["api"], compose()["services"]["tray"]
    assert api["image"] == tray["image"] == "plugway-api" and api["network_mode"] == "host"
    assert "network_mode" not in tray and tray["networks"] == ["tray"] and "env_file" not in tray
    assert sorted(v.split(":")[1] for v in tray["volumes"]) == ["/cache", "/tray"]
    assert tray["read_only"] and tray["tmpfs"] and tray["mem_limit"] and tray["pids_limit"]
    for s in (api, tray):
        assert s["cap_drop"] == ["ALL"] and s["security_opt"] == ["no-new-privileges:true"] and s["init"]
    assert not any("docker.sock" in v for s in (api, tray) for v in s["volumes"])


def test_every_setting_is_in_the_example() -> None:
    used = set(re.findall(r'e\("(PLUGWAY_\w+)"\)', (SERVER.parent / "plugway/config.py").read_text()))
    used |= set(re.findall(r"\$\{(PLUGWAY_\w+)", (SERVER / "docker-compose.yml").read_text()))
    assert used - set(re.findall(r"PLUGWAY_\w+", (SERVER / ".env.example").read_text())) == set()


def test_deploy_is_a_good_script() -> None:
    text = (SERVER / "deploy.sh").read_text()
    remote = text.split("<<'REMOTE'\n")[1].split("\nREMOTE")[0]
    for script in (text, remote):
        assert subprocess.run(["bash", "-n"], input=script, text=True, capture_output=True).stderr == ""
    assert "--exclude /server/.env" in text and "--network none" in remote
    assert remote.index("-m pytest") < remote.index("compose up")


def test_the_firewall_rules_name_the_trays_bridge() -> None:
    name = compose()["networks"]["tray"]["driver_opts"]["com.docker.network.bridge.name"]
    assert len(name) <= 15, "Linux takes no longer name"
    page = SERVER.parent / "docs/HARDENING.md"
    if not page.exists():
        pytest.skip("deploy.sh doesn't copy docs/, so the image has none")
    text = page.read_text()
    script = text.split("```sh\n")[1].split("```")[0]
    assert subprocess.run(["sh", "-n"], input=script, text=True, capture_output=True).stderr == ""
    assert f"BRIDGE={name}\n" in script
    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "100.64.0.0/10"):
        assert net in script
