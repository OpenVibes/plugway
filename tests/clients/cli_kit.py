"""What the tests of the programs on people's computers share. (Fixtures are in conftest.py.)"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "plugway" / "client" / "plugway.py"
# The oldest Python the programs must run on is the Mac's own 3.9.
OLD_PYTHON = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable
PYTHONS = [sys.executable, OLD_PYTHON]


class Cli:
    def __init__(self, home, python):
        self.home, self.python, self.output = home, python, ""

    def __call__(self, *args, stdin="", env=None, code=0):
        environment = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
                       "PYTHONUTF8": "1"}
        environment.update(env or {})
        done = subprocess.run([self.python, str(CLI), *args], input=stdin, env=environment, capture_output=True,
                              text=True, timeout=30)
        self.output += done.stdout + done.stderr
        assert "Traceback" not in done.stderr, done.stderr
        if code is not None:
            assert done.returncode == code, f"{args}: {done.returncode}\n{done.stdout}{done.stderr}"
        return done.stdout + done.stderr
