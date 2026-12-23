#!/usr/bin/env python3
"""plugway-power: starts and stops the apps on this computer when Plugway asks.

One file, standard library only, Python 3.9+. It knows only the units in ~/.config/plugway/power.json and takes no
command or argument over its socket, just an operation and the id of a unit.

  add compose <folder> [--name N]     a Docker Compose project
  add user <unit> [--name N]          a systemd user unit
  list, remove <id>, check            what it knows, and whether it works
  serve [--dir D]                     listen on D/power.sock (mode 600)
  install-service, uninstall-service  run `serve` as a systemd user service
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

VERSION = "0.1.1"
CONFIG = "~/.config/plugway/power.json"
SOCKET_DIR = "~/.local/share/plugway/power"
SERVICE = "plugway-power.service"
LINE_MAX = 4096
IDLE_S, LINE_S = 300, 10
MAX_CONNECTIONS = 32
TIMEOUT_S = {"status": 15, "start": 180, "stop": 90}
COMPOSE_FILES = ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")
UNIT_ID = re.compile(r"(compose|user):[A-Za-z0-9][A-Za-z0-9_.@-]{0,63}")
SERVICE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.@:-]{0,200}\.(service|socket|target|timer)")
ITSELF = "That is Plugway itself, which the helper never starts or stops."


class Fail(Exception):
    pass


def log(message):
    line = "".join(c if c.isprintable() else "?" for c in message)
    try:
        print(time.strftime("%H:%M:%S ") + line, file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass  # a full disk must not cost the caller the answer


def tilde(path):
    text, base = str(path), os.path.expanduser("~")
    return "~" + text[len(base):] if text == base or text.startswith(base + os.sep) else text


def config_path():
    return Path(os.path.expanduser(CONFIG))


# ------------------------------------------------------------------ units


def read_config():
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"units": []}
    except (OSError, ValueError) as e:
        raise Fail(f"Can't read {tilde(config_path())}: {e}") from None
    if not isinstance(data, dict) or not isinstance(data.get("units", []), list):
        raise Fail(f'{tilde(config_path())} must look like {{"units": [...]}}')
    data.setdefault("units", [])
    return data


def write_config(data):
    path = config_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    real = Path(os.path.realpath(path))
    fd, tmp = tempfile.mkstemp(dir=str(real.parent), prefix=".power.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        os.replace(tmp, real)
    except BaseException:
        os.unlink(tmp)
        raise


def compose_file(folder):
    return next((folder / n for n in COMPOSE_FILES if (folder / n).is_file()), None)


def plugway_folder(folder):
    """Is this Plugway's own project? By folder name, project name or image."""
    real = Path(os.path.realpath(folder))
    if real.name.lower() == "plugway":
        return True
    if real.name.lower() in ("server", "docker", "deploy") and real.parent.name.lower() == "plugway":
        return True
    patterns = {".env": r"(?m)^\s*(?:export\s+)?COMPOSE_PROJECT_NAME\s*=\s*[\"']?plugway[\"']?\s*$"}
    for name in COMPOSE_FILES:
        patterns[name] = r"(?m)^name:\s*[\"']?plugway[\"']?\s*(?:#.*)?$|^\s+image:\s*[\"']?plugway-api\b"
    for name, pattern in patterns.items():
        try:
            if re.search(pattern, (real / name).read_text(encoding="utf-8", errors="replace")):
                return True
        except OSError:
            pass
    return False


def plugway_unit(name):
    return bool(re.match(r"(?i)plugway([-@.]|$)", name))


def checked(raw):
    """One entry of power.json as a clean unit, or Fail with what is wrong with it."""
    if not isinstance(raw, dict):
        raise Fail("a unit must be an object")
    unit_id, kind, name = raw.get("id"), raw.get("kind"), raw.get("name")
    if not isinstance(unit_id, str) or not UNIT_ID.fullmatch(unit_id):
        raise Fail(f"bad id {unit_id!r}: use compose:<name> or user:<name>")
    if not isinstance(name, str) or not 0 < len(name) <= 80:
        raise Fail(f"{unit_id}: it needs a name")
    prefix = {"compose": "compose:", "systemd-user": "user:"}.get(kind)
    if not prefix or not unit_id.startswith(prefix):
        raise Fail(f"{unit_id}: kind must be compose (compose:…) or systemd-user (user:…)")
    if unit_id.split(":", 1)[1].lower() == "plugway":
        raise Fail(f"{unit_id}: {ITSELF}")
    unit = {"id": unit_id, "name": name, "kind": kind}
    if kind == "compose":
        folder = raw.get("dir")
        if not isinstance(folder, str) or not os.path.isabs(os.path.expanduser(folder)):
            raise Fail(f"{unit_id}: dir must be a full path or start with ~")
        unit["dir"] = Path(os.path.expanduser(folder))
        if plugway_folder(unit["dir"]):
            raise Fail(f"{unit_id}: {ITSELF}")
    else:
        service = raw.get("unit")
        if not isinstance(service, str) or not SERVICE_NAME.fullmatch(service):
            raise Fail(f"{unit_id}: unit must be a systemd name such as press.service")
        if plugway_unit(service):
            raise Fail(f"{unit_id}: {ITSELF}")
        unit["unit"] = service
    return unit


def load_units():
    """(units by id, problems). Read afresh each time, so `add` needs no restart."""
    units, problems = {}, []
    for raw in read_config()["units"]:
        try:
            unit = checked(raw)
            if unit["id"] in units:
                raise Fail(f"{unit['id']} is listed twice")
            units[unit["id"]] = unit
        except Fail as e:
            problems.append(str(e))
    return units, problems


# ------------------------------------------------------------------ docker and systemd


def run(command, folder=None, timeout=15):
    """(exit code, stdout, last line of stderr) of a fixed command; its whole group is killed on a time-out."""
    try:
        process = subprocess.Popen(command, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, start_new_session=True)
    except OSError as e:
        missing = folder if folder and not Path(folder).is_dir() else command[0]
        return 127, "", f"{tilde(missing)}: {e.strerror}"
    try:
        out, err = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            process.communicate(timeout=2)
        except subprocess.TimeoutExpired:  # something that left the group still holds the pipes
            process.stdout.close()
            process.stderr.close()
            process.wait()
        return 124, "", f"{command[0]} took longer than {timeout:g} s"
    lines = err.decode("utf-8", "replace").strip().splitlines()
    return process.returncode, out.decode("utf-8", "replace"), lines[-1][:300] if lines else ""


def containers(unit):
    code, out, error = run(["docker", "compose", "ps", "--all", "--format", "json"], str(unit["dir"]),
                           TIMEOUT_S["status"])
    if code:
        raise Fail(error or f"docker compose ps failed ({code})")
    try:
        try:
            found = json.loads(out or "[]")  # older Compose prints one array
        except ValueError:
            found = [json.loads(line) for line in out.splitlines() if line.strip()]  # newer: a line each
        found = [found] if isinstance(found, dict) else found
        return [dict(c) for c in found]
    except (ValueError, TypeError):
        raise Fail("docker compose ps printed something unexpected") from None


def state_of(unit):
    """(running|stopped|partial|unknown, why it is unknown)."""
    if unit["kind"] == "systemd-user":
        code, out, error = run(["systemctl", "--user", "is-active", "--", unit["unit"]], timeout=TIMEOUT_S["status"])
        word = out.strip()
        if word in ("active", "reloading"):
            return "running", ""
        if word in ("inactive", "failed"):
            return "stopped", ""
        return "unknown", word or error or f"systemctl failed ({code})"
    try:
        found = containers(unit)
    except Fail as e:
        return "unknown", str(e)
    states = [(str(c.get("State", "")).lower(), c.get("ExitCode", 0)) for c in found]
    if not any(s == "running" for s, _ in states):
        return "stopped", ""
    # A one-off container that finished well (a migration, say) doesn't make the project partial.
    return ("running", "") if all(s == "running" or (s, code) == ("exited", 0) for s, code in states) \
        else ("partial", "")


_locks, _locks_guard = {}, threading.Lock()


def switch(unit, op):
    """Start or stop one unit; never both at once."""
    with _locks_guard:
        lock = _locks.setdefault(unit["id"], threading.Lock())
    if not lock.acquire(timeout=TIMEOUT_S[op]):
        raise Fail(f"{unit['name']} is still busy with the last start or stop.")
    try:
        if unit["kind"] == "systemd-user":
            command, folder = ["systemctl", "--user", op, "--", unit["unit"]], None
        else:
            folder = str(unit["dir"])
            if any(str(c.get("Project", "")).lower() == "plugway" for c in containers(unit)):
                raise Fail(ITSELF)
            command = ["docker", "compose"] + (["up", "-d", "--no-build", "--no-recreate"] if op == "start"
                                              else ["stop"])
        began = time.monotonic()
        code, _, error = run(command, folder, TIMEOUT_S[op])
        if code:
            raise Fail(error or f"{command[0]} failed ({code})")
        state = state_of(unit)[0]
        log(f"{op} {unit['id']}: {state} ({time.monotonic() - began:.1f} s)")
        return state
    except Fail as e:
        log(f"{op} {unit['id']} failed: {e}")
        raise
    finally:
        lock.release()


# ------------------------------------------------------------------ the socket


def answer(line):
    """One request line to one reply. Nothing from the line reaches a command: only known ops and known ids."""
    try:
        request = json.loads(line.decode("utf-8"))
        op = request["op"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return {"ok": False, "error": 'Send one JSON object per line, such as {"op":"list"}.'}
    if op not in ("list", "status", "start", "stop"):
        return {"ok": False, "error": "Unknown op. There are list, status, start and stop."}
    try:
        units = load_units()[0]
        if op == "list":
            with ThreadPoolExecutor(max_workers=8) as pool:
                states = list(pool.map(state_of, units.values()))
            return {"ok": True, "units": [{"id": u["id"], "name": u["name"], "kind": u["kind"], "state": s}
                                          for u, (s, _) in zip(units.values(), states)]}
        wanted = request.get("unit")
        unit = units.get(wanted) if isinstance(wanted, str) else None
        if not unit:
            return {"ok": False, "error": "No unit with that id in power.json."}
        if op == "status":
            state, why = state_of(unit)
            return {"ok": True, "state": state, "error": why} if why else {"ok": True, "state": state}
        return {"ok": True, "state": switch(unit, op)}
    except Fail as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:  # a bug must not leave the caller waiting for a reply
        log(f"error while answering {op}: {type(e).__name__}: {e}")
        return {"ok": False, "error": "The power helper hit an error; see its log."}


def serve_connection(connection, slots):
    def reply(message):
        connection.settimeout(LINE_S)
        connection.sendall((json.dumps(message) + "\n").encode())

    buffer = b""
    try:
        with connection:
            deadline = None
            while True:
                if b"\n" not in buffer and len(buffer) <= LINE_MAX:
                    if buffer and deadline is None:
                        deadline = time.monotonic() + LINE_S
                    connection.settimeout(max(0.01, deadline - time.monotonic()) if buffer else IDLE_S)
                    chunk = connection.recv(4096)
                    if not chunk:
                        return
                    buffer += chunk
                    continue
                line, found, buffer = buffer.partition(b"\n")
                if not found or len(line) > LINE_MAX:
                    reply({"ok": False, "error": "That line is too long."})
                    return
                deadline = None
                if line.strip():
                    reply(answer(line))
    except OSError:
        pass
    finally:
        slots.release()


def listen(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / "power.sock"
    if os.path.lexists(path):
        if not stat.S_ISSOCK(os.lstat(path).st_mode):
            raise Fail(f"{tilde(path)} is there and is not a socket.")
        probe = socket.socket(socket.AF_UNIX)
        probe.settimeout(2)
        try:
            probe.connect(str(path))
        except ConnectionRefusedError:
            path.unlink()  # left over from a helper that didn't stop cleanly
        else:
            raise Fail("The power helper is already running.")
        finally:
            probe.close()
    server = socket.socket(socket.AF_UNIX)
    old = os.umask(0o177)
    try:
        server.bind(str(path))
    except OSError as e:
        raise Fail(f"Can't listen on {tilde(path)}: {e.strerror or e}") from None
    finally:
        os.umask(old)
    os.chmod(path, 0o600)
    server.listen(16)
    return server, path


def serve(folder):
    server, path = listen(folder)

    def stop(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
    try:
        for problem in load_units()[1]:
            log("power.json: " + problem)
    except Fail as e:
        log(str(e))
    log(f"listening on {tilde(path)}")
    try:
        while True:
            connection, _ = server.accept()
            if not slots.acquire(blocking=False):
                connection.close()
                continue
            threading.Thread(target=serve_connection, args=(connection, slots), daemon=True).start()
    finally:
        server.close()
        path.unlink(missing_ok=True)


# ------------------------------------------------------------------ commands


def cmd_add(a):
    config = read_config()
    taken = {u.get("id"): u for u in config["units"] if isinstance(u, dict)}
    if a.kind == "compose":
        folder = Path(os.path.abspath(os.path.expanduser(a.target)))
        if not compose_file(folder):
            inner = next((n for n in ("server", "docker", "deploy") if compose_file(folder / n)), None)
            hint = f" There is one in {tilde(folder / inner)}." if inner else ""
            raise Fail(f"No compose file in {tilde(folder)}.{hint}")
        same = next((i for i, u in taken.items() if u.get("dir")
                     and os.path.realpath(os.path.expanduser(str(u["dir"]))) == os.path.realpath(folder)), None)
        if same:
            raise Fail(f"That folder is already listed as {same}.")
        base = folder.parent.name if folder.name in ("server", "docker", "deploy") else folder.name
        stem = re.sub(r"[^a-z0-9_.-]+", "-", base.lower()).strip("-._") or "app"
        kind, extra = "compose", {"dir": tilde(folder)}
    else:
        service = a.target if SERVICE_NAME.fullmatch(a.target) else a.target + ".service"
        if not SERVICE_NAME.fullmatch(service):
            raise Fail(f"{a.target!r} isn't a systemd name such as press.service")
        same = next((i for i, u in taken.items() if u.get("unit") == service), None)
        if same:
            raise Fail(f"{service} is already listed as {same}.")
        base = stem = service.rsplit(".", 1)[0]
        kind, extra = "systemd-user", {"unit": service}
    prefix = "compose:" if a.kind == "compose" else "user:"
    unit_id, number = prefix + stem, 1
    while unit_id in taken:
        number += 1
        unit_id = f"{prefix}{stem}-{number}"
    name = a.name or re.sub(r"[-_]+", " ", base).strip().capitalize()
    unit = dict({"id": unit_id, "name": name, "kind": kind}, **extra)
    checked(unit)
    config["units"].append(unit)
    write_config(config)
    print(f"Added {unit_id} ({name}). In Plugway, link an app to it under its Connection section.")
    return 0


def cmd_remove(a):
    config = read_config()
    kept = [u for u in config["units"] if not (isinstance(u, dict) and u.get("id") == a.id)]
    if len(kept) == len(config["units"]):
        raise Fail(f"There is no unit {a.id}. See: list")
    config["units"] = kept
    write_config(config)
    print(f"Removed {a.id}. The app itself is left as it is.")
    return 0


def cmd_list(a):
    units, problems = load_units()
    for unit in units.values():
        where = tilde(unit["dir"]) if unit["kind"] == "compose" else unit["unit"]
        print(f"{unit['id']:<24} {unit['name']:<18} {where}")
    for problem in problems:
        print("problem: " + problem)
    if not units and not problems:
        print("No units yet. Add one: add compose <folder>, or add user <unit>")
    return 1 if problems else 0


def cmd_check(a):
    units, problems = load_units()
    print(f"{tilde(config_path())}: {len(units)} unit{'' if len(units) == 1 else 's'}")
    for unit in units.values():
        state, why = state_of(unit)
        if unit["kind"] == "compose" and not compose_file(unit["dir"]):
            why = f"no compose file in {tilde(unit['dir'])}"
            state = "unknown"
        elif unit["kind"] == "systemd-user" and state == "stopped":
            out = run(["systemctl", "--user", "show", "-p", "LoadState", "--value", "--", unit["unit"]])[1]
            if out.strip() == "not-found":
                state, why = "unknown", f"there is no unit {unit['unit']}"
        print(f"  {unit['id']:<24} {unit['name']:<18} {state}" + (f"  ({why})" if why else ""))
        if why:
            problems.append(f"{unit['id']}: {why}")
    for problem in problems:
        print("problem: " + problem)
    return 1 if problems else 0


def unit_text(folder, python=None, script=None):
    def quote(text):
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'

    command = [python or sys.executable, script or str(Path(__file__).resolve()), "serve", "--dir", str(folder)]
    return ("[Unit]\nDescription=Plugway power helper\n\n[Service]\nExecStart=" + " ".join(quote(c) for c in command)
            + "\nEnvironment=PYTHONUNBUFFERED=1\nRestart=on-failure\nRestartSec=5\n\n[Install]\n"
            "WantedBy=default.target\n")


def service_path():
    return Path(os.path.expanduser("~/.config/systemd/user")) / SERVICE


def cmd_install(a):
    if sys.platform != "linux":
        raise Fail("install-service writes a systemd unit, so it is for Linux. Here, run: serve")
    folder = Path(os.path.abspath(os.path.expanduser(a.dir)))
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)  # before a container mounts it and owns it
    path, text = service_path(), unit_text(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"Wrote {tilde(path)}:\n\n{text}")
    for command in (["systemctl", "--user", "daemon-reload"], ["systemctl", "--user", "enable", "--now", SERVICE]):
        code, _, error = run(command, timeout=60)
        if code:
            raise Fail(f"{' '.join(command)} failed: {error}")
    print(f"Started. Keep this file where it is: {tilde(Path(__file__).resolve())}")
    print("So it also runs while you are logged out: loginctl enable-linger")
    return 0


def cmd_uninstall(a):
    path = service_path()
    if not path.exists():
        print("There is no service to remove.")
        return 0
    run(["systemctl", "--user", "disable", "--now", SERVICE], timeout=60)
    path.unlink()
    run(["systemctl", "--user", "daemon-reload"], timeout=60)
    print(f"Removed {tilde(path)}. power.json is kept.")
    return 0


def parser():
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--dir", default=argparse.SUPPRESS, help="the socket's folder (default %s)" % SOCKET_DIR)
    p = argparse.ArgumentParser(prog="plugway-power", description=__doc__, parents=[shared],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="command", required=True, metavar="command")

    def add(name, run_command):
        s = sub.add_parser(name, parents=[shared])
        s.set_defaults(run=run_command)
        return s

    add("serve", lambda a: serve(Path(os.path.expanduser(a.dir))))
    add("check", cmd_check)
    add("list", cmd_list)
    s = add("add", cmd_add)
    s.add_argument("kind", choices=("compose", "user"))
    s.add_argument("target", help="a folder with a compose file, or a unit name")
    s.add_argument("--name")
    add("remove", cmd_remove).add_argument("id")
    add("install-service", cmd_install)
    add("uninstall-service", cmd_uninstall)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    a.dir = getattr(a, "dir", SOCKET_DIR)
    try:
        return a.run(a)
    except Fail as e:
        print(e, file=sys.stderr)
        return 1
    except OSError as e:
        print(f"{e.strerror or e}: {tilde(e.filename) if e.filename else ''}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
