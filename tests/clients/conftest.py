import shutil
import sys
import tempfile
from pathlib import Path

import pytest

import clients_standin
from cli_kit import OLD_PYTHON, PYTHONS, Cli


@pytest.fixture(autouse=True)
def fake_home(tmp_path, monkeypatch):
    """No test in this folder ever sees the real home."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return home


@pytest.fixture(scope="session")
def standin_server():
    server = clients_standin.Standin()
    yield server
    server.close()


@pytest.fixture
def standin(standin_server):
    standin_server.reset()
    return standin_server


@pytest.fixture
def short_dir():
    """Unix socket paths must be short, and pytest's tmp_path on macOS is not."""
    path = Path(tempfile.mkdtemp(prefix="pw-", dir="/tmp"))
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def cli(fake_home, standin):
    return Cli(fake_home, sys.executable)


@pytest.fixture
def old_cli(fake_home, standin):
    return Cli(fake_home, OLD_PYTHON)


@pytest.fixture(params=PYTHONS, ids=["venv", "python39"])
def any_cli(request, fake_home, standin):
    return Cli(fake_home, request.param)
