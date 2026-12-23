#!/usr/bin/env python3
"""plugway: your Plugway server from the command line.

One file, standard library only, Python 3.9+. Get it from your server:  curl -O http://<server>:8640/cli.py

  login <server>            save the server and a key      status, doctor
  apps, find <words>, describe <app.tool>…, call <app.tool> ['<json>']
  wake <app>, sleep <app>, set <name> on|off, log [-f]
  scan                      list the MCP servers your agents know and report them
  connect <agent>…|--all    point agents at Plugway (--dry-run shows the change)
  disconnect <agent>…       put back what connect took out

Agents: claude-code, codex, gemini, antigravity, opencode.
Exit codes: 0 done, 1 failed, 2 wrong usage, 3 NOT DONE (a rule or a person said no, or not yet).
"""

from __future__ import annotations

import argparse
import copy
import datetime
import getpass
import hashlib
import http.client
import json
import os
import re
import socket
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

VERSION = "0.1.1"
USER_AGENT = "plugway-cli/" + VERSION
PROTOCOL = "2025-06-18"
CALL_TIMEOUT_S = 300
LOOPBACK = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}
DOTS = "••••"


class Fail(Exception):
    """Something to tell the person in one sentence."""


class ApiError(Fail):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status


def plain(text, keep="\n\t"):
    """Text without what could drive the terminal: names and answers come from other programs."""
    text = re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]",
                  lambda m: m.group(0) if m.group(0) in keep else f"\\x{ord(m.group(0)):02x}", text)
    return text.encode("utf-8", "backslashreplace").decode()


def say(text=""):
    print(plain(text.replace("\r\n", "\n")), flush=True)


def say_line(text):
    print(plain(text, keep=""), flush=True)


def home():
    return Path(os.path.expanduser("~"))  # follows $HOME


def tilde(path):
    text, base = str(path), str(home())
    return "~" + text[len(base):] if text == base or text.startswith(base + os.sep) else text


def this_computer():
    return socket.gethostname().split(".")[0] or "computer"


# ------------------------------------------------------------------ files


def write_atomic(path, data, mode=None):
    """Replace a file in one step. Writes through a symlink and keeps the file's mode (new files: 0600)."""
    real = Path(os.path.realpath(path))
    real.parent.mkdir(parents=True, exist_ok=True)
    if mode is None:
        mode = real.stat().st_mode & 0o7777 if real.exists() else 0o600
    fd, tmp = tempfile.mkstemp(dir=str(real.parent), prefix="." + real.name + ".")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, real)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def own_dir():
    path = home() / ".config" / "plugway"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        raise Fail(f"Can't read {tilde(path)}: {e}") from None


def load_config():
    path = home() / ".config" / "plugway" / "cli.json"
    config = load_json(path, {})
    if not isinstance(config, dict):
        raise Fail(f"{tilde(path)} is damaged. Run plugway login again after moving it away.")
    return config


def save_private(name, value):
    write_atomic(own_dir() / name, (json.dumps(value, indent=2) + "\n").encode(), 0o600)


# ------------------------------------------------------------------ hiding secrets

SECRET_HOLDERS = {"headers", "env", "http_headers", "environment"}
SECRET_WORD = re.compile(r"(?i)(token|secret|passw|authorization|cookie|credential|api[-_]?key|^key$)")
KNOWN_TOKEN = re.compile(r"(pw[ks]_|sk-|ghp_|gho_|github_pat_|xox[abp]-|AIza)[A-Za-z0-9_\-]{3,}")
SECRET_FLAG = re.compile(r"(?i)^--?[\w-]*(token|key|secret|password|header|auth)[\w-]*$|^-H$")


def looks_random(text):
    return len(text) >= 24 and bool(re.fullmatch(r"[A-Za-z0-9_\-+=.]+", text)) \
        and bool(re.search(r"\d", text)) and bool(re.search(r"[A-Za-z]", text)) and "." not in text


def hide_url(url):
    try:
        u = urlsplit(url)
        netloc = DOTS + "@" + u.netloc.rsplit("@", 1)[1] if "@" in u.netloc else u.netloc
        path = "/".join(DOTS if looks_random(p) else p for p in u.path.split("/"))
        query = "&".join(p.split("=", 1)[0] + "=" + DOTS if "=" in p else DOTS for p in u.query.split("&") if p)
        return urlunsplit((u.scheme, netloc, path, query, ""))
    except ValueError:
        return DOTS


def scrub(text):
    if "://" in text:
        text = re.sub(r"https?://[^\s\"']+", lambda m: hide_url(m.group(0)), text)
    text = re.sub(r"(?i)\b(bearer|basic)\s+[^\s\"']+", lambda m: m.group(1) + " " + DOTS, text)
    text = re.sub(r"(?i)((?:token|key|secret|password)[\w-]*=)[^\s&\"']+", lambda m: m.group(1) + DOTS, text)
    return DOTS if looks_random(text) else KNOWN_TOKEN.sub(DOTS, text)


def hide_args(args):
    out, hidden = [], False
    for arg in args:
        arg = str(arg)
        out.append(DOTS if hidden else scrub(arg))
        hidden = bool(SECRET_FLAG.match(arg))
    return out


def hide(value, secret=False, name=""):
    """A copy of a config entry that can be shown: keys and header/env values replaced by dots."""
    if isinstance(value, dict):
        return {k: hide(v, secret or k in SECRET_HOLDERS or bool(SECRET_WORD.search(k) and "env" not in k), k)
                for k, v in value.items()}
    if isinstance(value, list):
        if name in ("args", "command"):
            return hide_args(value)
        return [hide(v, secret) for v in value]
    if isinstance(value, str):
        if secret:
            return "Bearer " + DOTS if value.startswith("Bearer ") else DOTS
        return scrub(value)
    return value


# ------------------------------------------------------------------ server


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def clean_url(text):
    text = text.strip()
    explicit = "://" in text
    try:
        u = urlsplit(text if explicit else "http://" + text)
    except ValueError:
        raise Fail("Give the server's address, for example http://my-server:8640") from None
    try:
        port = u.port
    except ValueError:
        raise Fail(f"{scrub(text)} has a port that isn't a number.") from None
    if u.scheme not in ("http", "https") or not u.hostname or re.search(r"[@\s\x00-\x1f]", u.netloc):
        raise Fail("Give the server's address, for example http://my-server:8640")
    netloc = u.netloc if explicit or port else u.netloc + ":8640"
    path = re.sub(r"(/(mcp|app|api/v1))?/*$", "", u.path)
    return f"{u.scheme}://{netloc}{path}"


class Server:
    def __init__(self, url, token=""):
        self.url, self.token = url.rstrip("/"), token
        self._session = None
        handlers = [NoRedirect()]
        if urlsplit(self.url).hostname in LOOPBACK:
            handlers.append(urllib.request.ProxyHandler({}))
        self.opener = urllib.request.build_opener(*handlers)

    def send(self, method, path, body=None, headers=None, timeout=30):
        head = {"User-Agent": USER_AGENT, "Content-Type": "application/json"}
        if self.token:
            head["Authorization"] = "Bearer " + self.token
        head.update(headers or {})
        data = None if body is None else json.dumps(body).encode()
        try:
            req = urllib.request.Request(self.url + path, data=data, headers=head, method=method)
            with self.opener.open(req, timeout=timeout) as resp:
                return resp.headers, resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read().decode("utf-8", "replace"))["detail"]
            except (ValueError, KeyError, TypeError, OSError):
                detail = f"The server answered {e.code} {e.reason}."
            raise ApiError(e.code, scrub(str(detail))) from None
        except (OSError, ValueError, http.client.HTTPException) as e:
            why = getattr(e, "reason", e)
            raise Fail(f"Can't reach Plugway at {self.url} ({scrub(str(why))}). "
                       "Is it running, and is this computer on the same network?") from None

    def rest(self, method, path, body=None, timeout=30):
        _, text = self.send(method, "/api/v1" + path, body, timeout=timeout)
        try:
            answer = json.loads(text)
        except (ValueError, RecursionError):
            answer = None
        if not isinstance(answer, dict):
            raise Fail(f"{self.url} doesn't answer like a Plugway server.")
        return answer

    def _rpc(self, message, timeout):
        headers = {"Accept": "application/json, text/event-stream"}
        if self._session is not None:
            headers["MCP-Protocol-Version"] = PROTOCOL
            if self._session:
                headers["Mcp-Session-Id"] = self._session
        head, text = self.send("POST", "/mcp", message, headers, timeout)
        if "id" not in message:
            return head, None
        if "text/event-stream" in (head.get("Content-Type") or ""):
            chunks = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
        else:
            chunks = [text]
        for chunk in chunks:
            try:
                answer = json.loads(chunk)
            except ValueError:
                continue
            if isinstance(answer, dict) and answer.get("id") == message["id"]:
                if answer.get("error"):
                    raise Fail(scrub(str(answer["error"].get("message", "The server refused the request."))))
                return head, answer.get("result") or {}
        raise Fail(f"{self.url}/mcp didn't answer like an MCP server.")

    def initialize(self):
        if self._session is None:
            head, result = self._rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": PROTOCOL, "capabilities": {},
                "clientInfo": {"name": "plugway-cli", "version": VERSION}}}, 20)
            self._session = head.get("Mcp-Session-Id") or ""
            self._rpc({"jsonrpc": "2.0", "method": "notifications/initialized"}, 20)

    def tool(self, name, arguments):
        """Call one of Plugway's MCP tools; returns (text, is_error)."""
        self.initialize()
        _, result = self._rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                               "params": {"name": name, "arguments": arguments}}, CALL_TIMEOUT_S)
        parts = []
        for item in result.get("content") or []:
            if item.get("type") == "text":
                parts.append(item.get("text", ""))
            else:
                size = len(item.get("data", "")) * 3 // 4
                parts.append(f"[{item.get('type', 'item')}: {item.get('mimeType', 'unknown')}, "
                             f"{max(1, size // 1024)} KB, not shown here]")
        return "\n".join(parts), bool(result.get("isError"))

    def can_rest(self):
        try:
            self.rest("GET", "/apps")
            return True
        except ApiError as e:
            if e.status in (401, 403):
                return False
            raise

    def can_mcp(self):
        try:
            self.initialize()
            return True
        except ApiError as e:
            if e.status in (401, 403):
                return False
            raise

    def scope(self):
        rest, mcp = self.can_rest(), self.can_mcp()
        return "full" if rest and mcp else "read" if rest else "agent" if mcp else None


def logged_in():
    config = load_config()
    if not config.get("server") or not config.get("key"):
        raise Fail("Not signed in. Run: plugway login http://<server>:8640")
    return config


def server_for(kind):
    """The saved server, refusing early when the saved key can't do `kind` (mcp, rest or write)."""
    config = logged_in()
    scope = config.get("scope", "full")
    if kind == "mcp" and scope == "read":
        raise Fail("This key is read only, so it can't use the tools. Sign in with an agent or full key.")
    if kind != "mcp" and scope == "agent":
        raise Fail("This is an agent key: only apps, find, describe and call work with it. "
                   "For the rest, sign in with a full key.")
    if kind == "write" and scope == "read":
        raise Fail("This key is read only. Sign in with a full key.")
    return Server(config["server"], config["key"])


# ------------------------------------------------------------------ cuts that can be undone exactly

CONTEXT = 80


def cut_span(text, a, b, keep=""):
    """Remove text[a:b]; also return what it takes to put it back where it was."""
    piece = {"left": text[max(0, a - CONTEXT):a], "cut": text[a:b], "keep": keep, "right": text[b:b + CONTEXT]}
    return text[:a] + keep + text[b:], piece


def uncut(text, pieces):
    """Undo cuts in reverse order. None when the surroundings of one of them have changed since."""
    for piece in reversed(pieces):
        left, keep, right = piece["left"], piece["keep"], piece["right"]
        mark = left + keep + right
        at = text.find(mark) if mark else 0
        if at < 0 or mark and text.find(mark, at + 1) >= 0:
            return None
        start = at + len(left)
        if len(left) < CONTEXT and at != 0 or len(right) < CONTEXT and at + len(mark) != len(text):
            return None  # the cut touched the start or end of the file, and that has moved
        text = text[:start] + piece["cut"] + text[start + len(keep):]
    return text


# ------------------------------------------------------------------ JSON with positions

_TAIL = re.compile(r"(?:[ \t]*//[^\r\n]*)?")
_SKIP = re.compile(r"(?:\s+|//[^\r\n]*|/\*.*?\*/)+", re.S)
_STRING = re.compile(r'"(?:[^"\\\r\n]|\\.)*"')
_SCALAR = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null")


class Node:
    def __init__(self, start):
        self.start, self.end, self.members, self.value = start, start, [], None


class Member:
    def __init__(self, name, start, node):
        self.name, self.start, self.node, self.comma = name, start, node, None


class Json:
    """A JSON (or JSONC) text parsed with the position of every object member, so edits leave the rest alone."""

    def __init__(self, text):
        self.text = text
        self.line_comments, self.has_comments, self.trailing_commas = set(), False, False
        at = self._skip(0)
        self.root, at = self._value(at, 0)
        if self._skip(at) != len(text):
            raise ValueError(f"extra text at line {self._line(at)}")

    def _line(self, at):
        return self.text.count("\n", 0, at) + 1

    def _skip(self, at):
        m = _SKIP.match(self.text, at)
        if not m:
            return at
        for c in re.finditer(r"//[^\r\n]*|/\*.*?\*/", m.group(0), re.S):
            self.has_comments = True
            if c.group(0).startswith("//"):
                self.line_comments.add(at + c.end())
        return m.end()

    def _string(self, at):
        m = _STRING.match(self.text, at)
        if not m:
            raise ValueError(f"expected a string at line {self._line(at)}")
        return json.loads(m.group(0)), m.end()

    def _value(self, at, depth):
        text, node = self.text, Node(at)
        first = text[at:at + 1]
        if depth > 100:
            raise ValueError("nested too deeply")
        if first == '"':
            node.value, node.end = self._string(at)
        elif first in ("{", "["):
            closer = "}" if first == "{" else "]"
            node.value = {} if first == "{" else []
            at = self._skip(at + 1)
            comma = False
            while text[at:at + 1] != closer:
                if first == "{":
                    key_at = at
                    key, at = self._string(at)
                    at = self._skip(at)
                    if text[at:at + 1] != ":":
                        raise ValueError(f"expected ':' at line {self._line(at)}")
                    child, at = self._value(self._skip(at + 1), depth + 1)
                    member = Member(key, key_at, child)
                    node.members.append(member)
                    node.value[key] = child.value
                else:
                    child, at = self._value(at, depth + 1)
                    node.value.append(child.value)
                at = self._skip(at)
                comma = text[at:at + 1] == ","
                if comma:
                    if first == "{":
                        node.members[-1].comma = at
                    at = self._skip(at + 1)
                elif text[at:at + 1] != closer:
                    raise ValueError(f"expected ',' or '{closer}' at line {self._line(at)}")
            self.trailing_commas = self.trailing_commas or comma
            node.end = at + 1
        else:
            m = _SCALAR.match(text, at)
            if not m:
                raise ValueError(f"unexpected text at line {self._line(at)}")
            node.value, node.end = json.loads(m.group(0)), m.end()
        return node, node.end

    def find(self, path):
        node = self.root
        for name in path:
            found = [m for m in node.members if m.name == name]
            if not found or not isinstance(found[-1].node.value, dict):
                return None
            node = found[-1].node
        return node


def blank_before(text, at):
    while at > 0 and text[at - 1] in " \t\r\n":
        at -= 1
    return at


def line_indent(text, at):
    start = text.rfind("\n", 0, at) + 1
    return re.match(r"[ \t]*", text[start:]).group(0)


def indent_unit(text):
    m = re.search(r"\n([ \t]+)\S", text)
    return m.group(1) if m else "  "


def render(value, text, indent):
    """One JSON value in the file's style, its following lines indented by `indent`."""
    if "\n" not in text.strip() and len(text.strip()) > 2:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    newline = "\r\n" if "\r\n" in text else "\n"
    return json.dumps(value, ensure_ascii=False, indent=indent_unit(text)).replace("\n", newline + indent)


def cut_member(text, path, name):
    """Take one member out; returns (new text, what is needed to put it back)."""
    doc = Json(text)
    node = doc.find(path)
    index = [m.name for m in node.members].index(name)
    member, last = node.members[index], len(node.members) - 1
    names = [m.name for m in node.members]
    own_end = member.comma + 1 if member.comma else member.node.end
    tail = _TAIL.match(text, own_end).group(0)  # a comment on the same line belongs to this entry
    record = {"path": list(path), "name": name, "raw": text[member.start:member.node.end], "tail": tail,
              "indent": line_indent(text, member.start),
              "after": names[index - 1] if index else None,
              "before": names[index + 1] if index < last else None}
    start = blank_before(text, member.start)
    end = own_end + len(tail)
    if index < last:
        cuts = [(start, end)]
    elif index:
        comma = node.members[index - 1].comma
        cuts = [(comma, comma + 1), (start, end)]
    else:
        inner = text[node.start + 1:start] + text[end:node.end - 1]
        cuts = [(node.start + 1, node.end - 1)] if not inner.strip() else [(start, end)]
    record["pieces"] = []
    for a, b in reversed(cuts):
        keep = "\n" if a in doc.line_comments and not text[b:].startswith(("\n", "\r")) else ""
        text, piece = cut_span(text, a, b, keep)
        record["pieces"].append(piece)
    return text, record


def put_member(text, path, name, value=None, record=None):
    """Add a member (a new value, or the exact text cut earlier). Returns (text, containers it had to create)."""
    created = []
    if record:
        exact = uncut(text, record["pieces"])
        if exact is not None:
            node = Json(exact).find(path)
            if node is not None and name in node.value:
                return exact, created
    doc = Json(text)
    for depth in range(len(path)):
        if doc.find(path[:depth + 1]) is None:
            if any(m.name == path[depth] for m in doc.find(path[:depth]).members):
                raise Fail(f'"{path[depth]}" is not an object, so nothing can be added to it.')
            text, _ = put_member(text, path[:depth], path[depth], value={})
            created.append(list(path[:depth + 1]))
            doc = Json(text)
    node = doc.find(path)
    members = node.members
    names = [m.name for m in members]
    inline = bool(members) and "\n" not in text[node.start:node.end] or "\n" not in text.strip() and len(text) > 2
    base = line_indent(text, node.start)
    own_line = members and not text[text.rfind("\n", 0, members[0].start) + 1:members[0].start].strip()
    indent = line_indent(text, members[0].start) if own_line else base + indent_unit(text)
    newline = "\r\n" if "\r\n" in text else "\n"
    tail = ""
    if record:
        raw = record["raw"].replace("\n" + record["indent"], "\n" + indent) if not inline else record["raw"]
        tail = "" if inline else record.get("tail", "")
    else:
        raw = json.dumps(name) + (":" if inline and ", " not in text and ": " not in text else ": ") \
            + render(value, text, indent)
    index = len(members)
    if record:
        if record["after"] in names:
            index = names.index(record["after"]) + 1
        elif record["before"] in names:
            index = names.index(record["before"])
    if index < len(members):
        at = members[index].start if inline else blank_before(text, members[index].start)
        piece = raw + ", " if inline else newline + indent + raw + "," + tail
        return text[:at] + piece + text[at:], created
    if members:
        end = members[-1].node.end
        comma = members[-1].comma
        if inline:
            at, piece = (comma + 1, raw + ",") if comma else (end, (", " if ": " in text else ",") + raw)
            return text[:at] + piece + text[at:], created
        at = blank_before(text, node.end - 1)
        text = text[:at] + newline + indent + raw + ("," if comma else "") + tail + text[at:]
        return (text if comma else text[:end] + "," + text[end:]), created
    if inline:
        return text[:node.start + 1] + raw + text[node.start + 1:], created
    interior = text[node.start + 1:node.end - 1]
    if not interior.strip():
        return text[:node.start + 1] + newline + indent + raw + tail + newline + base + text[node.end - 1:], created
    at = blank_before(text, node.end - 1)
    return text[:at] + newline + indent + raw + tail + text[at:], created


# ------------------------------------------------------------------ TOML, as much as Codex needs

_BARE_KEY = re.compile(r"[A-Za-z0-9_\-]+")
_DATE = re.compile(r"\d{4}-\d\d-\d\d(?:[Tt ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:[Zz]|[+-]\d\d:\d\d)?)?|\d\d:\d\d:\d\d(?:\.\d+)?")
_NUMBER = re.compile(r"[+-]?(?:inf|nan|0x[0-9A-Fa-f_]+|0o[0-7_]+|0b[01_]+|\d[\d_]*(?:\.\d[\d_]*)?(?:[eE][+-]?\d[\d_]*)?)")
_ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", "e": "\x1b", '"': '"', "\\": "\\"}


class Toml:
    """Reads a whole TOML file strictly and remembers where each table starts and ends."""

    def __init__(self, text):
        self.text, self.at = text, 0
        self.data = {}
        self.sections = [{"header": (), "start": 0, "end": 0}]
        self.assigned = []  # (section header, full key path)
        table, seen = self.data, set()
        while True:
            self._blank(newlines=True)
            if self.at >= len(text):
                break
            line = text.rfind("\n", 0, self.at) + 1
            if text[self.at] == "[":
                array = text.startswith("[[", self.at)
                self.at += 2 if array else 1
                header = self._key()
                self._expect("]]" if array else "]")
                table = self._table(self.data, header[:-1])
                if array:
                    items = table.setdefault(header[-1], [])
                    if not isinstance(items, list):
                        self._fail("a table is defined twice")
                    items.append({})
                    table = items[-1]
                else:
                    if header in seen:
                        self._fail("a table is defined twice")
                    seen.add(header)
                    table = self._table(table, header[-1:])
                self.sections.append({"header": header, "start": line, "end": 0})
            else:
                key = self._key()
                self._expect("=")
                self._blank()
                value = self._value(0)
                self._assign(table, key, value)
                header = self.sections[-1]["header"]
                self.assigned.append((header, header + key))
            self._blank()
            if self.at < len(text) and text[self.at] not in "\r\n":
                self._fail("unexpected text")
            end = text.find("\n", self.at)
            self.sections[-1]["end"] = len(text) if end < 0 else end + 1

    def _fail(self, why):
        raise ValueError(f"{why} at line {self.text.count(chr(10), 0, self.at) + 1}")

    def _blank(self, newlines=False):
        pattern = r"(?:[ \t\r\n]+|#[^\n]*)*" if newlines else r"[ \t]*(?:#[^\r\n]*)?"
        self.at = re.compile(pattern).match(self.text, self.at).end()

    def _expect(self, what):
        self.at = re.compile(r"[ \t]*").match(self.text, self.at).end()
        if not self.text.startswith(what, self.at):
            self._fail(f"expected {what}")
        self.at += len(what)

    def _key(self):
        parts = []
        while True:
            self.at = re.compile(r"[ \t]*").match(self.text, self.at).end()
            if self.text[self.at:self.at + 1] in ('"', "'"):
                parts.append(self._string())
            else:
                m = _BARE_KEY.match(self.text, self.at)
                if not m:
                    self._fail("expected a name")
                parts.append(m.group(0))
                self.at = m.end()
            self.at = re.compile(r"[ \t]*").match(self.text, self.at).end()
            if not self.text.startswith(".", self.at):
                return tuple(parts)
            self.at += 1

    def _table(self, table, path):
        for part in path:
            table = table.setdefault(part, {})
            if isinstance(table, list) and table:
                table = table[-1]
            if not isinstance(table, dict):
                self._fail("a name is used as both a value and a table")
        return table

    def _assign(self, table, key, value):
        table = self._table(table, key[:-1])
        if key[-1] in table:
            self._fail("a name is set twice")
        table[key[-1]] = value

    def _string(self):
        text, at = self.text, self.at
        for quote_mark in ('"""', "'''"):
            if text.startswith(quote_mark, at):
                pattern = r'"""((?:\\.|[^\\])*?"{0,2})"""(?!")' if quote_mark == '"""' else r"'''(.*?'{0,2})'''(?!')"
                m = re.compile(pattern, re.S).match(text, at)
                if not m:
                    self._fail("an unfinished string")
                self.at = m.end()
                body = re.sub(r"^\r?\n", "", m.group(1))
                return self._unescape(body) if quote_mark == '"""' else body
        pattern = r'"((?:\\.|[^"\\\n])*)"' if text[at] == '"' else r"'([^'\n]*)'"
        m = re.compile(pattern).match(text, at)
        if not m:
            self._fail("an unfinished string")
        self.at = m.end()
        return self._unescape(m.group(1)) if text[at] == '"' else m.group(1)

    def _unescape(self, body):
        def one(m):
            code = m.group(1)
            if code[0] in "uUx" and len(code) > 1:
                return chr(int(code[1:], 16))
            if code.strip() == "" and "\n" in code:
                return ""
            if code not in _ESCAPES:
                self._fail("an unknown escape in a string")
            return _ESCAPES[code]

        return re.sub(r"\\(u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8}|x[0-9A-Fa-f]{2}|[ \t\r]*\n\s*|.)", one, body)

    def _value(self, depth):
        first = self.text[self.at:self.at + 1]
        if depth > 50:
            self._fail("nested too deeply")
        if first in ('"', "'"):
            return self._string()
        if first in ("[", "{"):
            closer = "]" if first == "[" else "}"
            out = [] if first == "[" else {}
            self.at += 1
            while True:
                self._blank(newlines=True)
                if self.text.startswith(closer, self.at):
                    self.at += 1
                    return out
                if first == "[":
                    out.append(self._value(depth + 1))
                else:
                    key = self._key()
                    self._expect("=")
                    self._blank()
                    self._assign(out, key, self._value(depth + 1))
                self._blank(newlines=True)
                if self.text.startswith(",", self.at):
                    self.at += 1
                elif not self.text.startswith(closer, self.at):
                    self._fail(f"expected , or {closer}")
        for word, value in (("true", True), ("false", False)):
            if self.text.startswith(word, self.at):
                self.at += len(word)
                return value
        for pattern, convert in ((_DATE, str), (_NUMBER, None)):
            m = pattern.match(self.text, self.at)
            if m:
                self.at = m.end()
                raw = m.group(0)
                if convert:
                    return raw
                plain = raw.replace("_", "")
                if re.fullmatch(r"[+-]?\d+|0[xob]\w+", plain):
                    return int(plain, 0) if plain.startswith("0") and len(plain) > 1 else int(plain)
                return float(plain)
        self._fail("a value this reader doesn't know")


def toml_text(value):
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{toml_key(k)} = {toml_text(v)}" for k, v in value.items()) + " }"
    return json.dumps(value, ensure_ascii=False)


def toml_key(name):
    return name if _BARE_KEY.fullmatch(name) else json.dumps(name)


def toml_section(name, value):
    lines = [f"[mcp_servers.{toml_key(name)}]"] + [f"{toml_key(k)} = {toml_text(v)}" for k, v in value.items()]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ the agents' files

AGENTS = {
    "claude-code": ("Claude Code", (".claude.json",), (".claude",)),
    "codex": ("Codex", (".codex/config.toml",), (".codex",)),
    "gemini": ("Gemini CLI", (".gemini/settings.json",), (".gemini/settings.json",)),
    "antigravity": ("Antigravity", (".gemini/config/mcp_config.json", ".gemini/antigravity/mcp_config.json"),
                    (".gemini/antigravity",)),
    "opencode": ("OpenCode", (".config/opencode/opencode.json", ".config/opencode/opencode.jsonc"),
                 (".config/opencode",)),
}
ALIASES = {"claude": "claude-code", "gemini-cli": "gemini", "agy": "antigravity"}


class ConfigFile:
    def __init__(self, agent, path):
        self.agent, self.path = agent, path
        self.exists = os.path.lexists(path) and os.path.exists(path)
        self.raw, self.text, self.bom = b"", "", False
        self.error = None  # why it can't be read
        self.locked = None  # why it can be read but not changed
        self.entries = []
        if self.exists:
            try:
                self.raw = path.read_bytes()
                text = self.raw.decode("utf-8")
                self.bom = text.startswith("\ufeff")
                self.text = text[1:] if self.bom else text
                if not os.access(os.path.realpath(path), os.W_OK):
                    self.locked = "it is read only"
            except (OSError, UnicodeDecodeError) as e:
                self.error = getattr(e, "strerror", None) or "it isn't UTF-8 text"
        if self.error is None:
            try:
                self.entries = self.read(self.text)
            except (ValueError, RecursionError) as e:
                self.error = str(e)

    def data(self, text):
        return (b"\xef\xbb\xbf" if self.bom else b"") + text.encode()


class JsonConfig(ConfigFile):
    def blank(self):
        return "{}\n"

    def containers(self, data):
        if self.agent == "opencode":
            mcp = data.get("mcp")
            if isinstance(mcp, dict) and is_v2(mcp):
                return [("mcp",), ("mcp", "servers")]
            return [("mcp",)]
        found = [("mcpServers",)]
        if self.agent == "claude-code" and isinstance(data.get("projects"), dict):
            found += [("projects", p, "mcpServers") for p, v in data["projects"].items()
                      if isinstance(v, dict) and v.get("mcpServers")]
        return found

    def read(self, text):
        if not text.strip():
            return []
        doc = Json(text)
        if not isinstance(doc.root.value, dict):
            raise ValueError("it isn't a JSON object")
        if doc.trailing_commas:
            self.locked = "it has trailing commas"
        elif doc.has_comments and self.agent == "opencode":
            self.locked = "it has comments"
        entries = []
        for path in self.containers(doc.root.value):
            node = doc.find(path)
            if node is None:
                continue
            names = [m.name for m in node.members]
            if len(names) != len(set(names)):
                raise ValueError(f"{'.'.join(path)} lists a name twice")
            for name, value in node.value.items():
                if isinstance(value, dict) and not (path == ("mcp",) and name == "servers"):
                    entries.append(entry(self.agent, name, value, path))
        return entries

    def target(self, text):
        if self.agent != "opencode":
            return ("mcpServers",)
        mcp = Json(text).root.value.get("mcp")
        return ("mcp", "servers") if isinstance(mcp, dict) and is_v2(mcp) else ("mcp",)

    def remove(self, text, item):
        return cut_member(text, tuple(item["path"]), item["name"])

    def add(self, text, value):
        """Add the plugway entry; returns (text, path, containers created)."""
        text = text if text.strip() else self.blank()
        path = self.target(text)
        if self.agent == "opencode" and path == ("mcp", "servers"):
            value = {k: v for k, v in value.items() if k != "enabled"}
        text, created = put_member(text, path, "plugway", value=value)
        return text, list(path), created

    def restore(self, text, record):
        text = text if text.strip() else self.blank()
        return put_member(text, tuple(record["path"]), record["name"], record=record)[0]

    def prune(self, text, containers):
        for path in reversed(containers):
            node = Json(text).find(tuple(path))
            if node is not None and not node.members:
                text = cut_member(text, tuple(path[:-1]), path[-1])[0]
        return text

    def show(self, item, value):
        return [f"{'.'.join(item)}: {json.dumps(hide(value), ensure_ascii=False)}"]


def is_v2(mcp):
    servers = mcp.get("servers")
    return isinstance(servers, dict) and not {"type", "url", "command"} & set(servers)


class TomlConfig(ConfigFile):
    def blank(self):
        return ""

    def read(self, text):
        doc = Toml(text)
        servers = doc.data.get("mcp_servers", {})
        if not isinstance(servers, dict):
            raise ValueError("mcp_servers isn't a table")
        for header, full in doc.assigned:
            if full[0] == "mcp_servers" and (len(header) < 2 or header[0] != "mcp_servers"):
                self.locked = "it sets mcp_servers without a [mcp_servers.<name>] table"
        return [entry("codex", name, value, ("mcp_servers",))
                for name, value in servers.items() if isinstance(value, dict)]

    def remove(self, text, item):
        doc = Toml(text)
        name = item["name"]
        mine = [i for i, s in enumerate(doc.sections) if s["header"][:2] == ("mcp_servers", name)]
        chunks = [{"text": text[doc.sections[i]["start"]:doc.sections[i]["end"]],
                   "after": list(doc.sections[i - 1]["header"])} for i in mine]
        pieces = []
        for i in reversed(mine):
            start, end = doc.sections[i]["start"], doc.sections[i]["end"]
            gap_before = not text[:start].strip() or bool(re.search(r"\n[ \t\r]*\n$", text[:start]))
            if gap_before:
                end = re.compile(r"(?:[ \t]*\r?\n)*").match(text, end).end()
            if end >= len(text):  # the last table: don't leave a blank line at the end
                head = text[:start]
                start = head.index("\n", len(head.rstrip())) + 1 if head.strip() else 0
            text, piece = cut_span(text, start, end)
            pieces.append(piece)
        return text, {"name": name, "chunks": chunks, "pieces": pieces}

    def append(self, text, block):
        newline = "\r\n" if "\r\n" in text else "\n"
        block = block.replace("\r\n", "\n").rstrip("\n").replace("\n", newline) + newline
        if not text.strip():
            return text + block
        text = text if text.endswith("\n") else text + newline
        return text + ("" if text.endswith(newline * 2) else newline) + block

    def add(self, text, value):
        return self.append(text, toml_section("plugway", value)), ["mcp_servers"], []

    def restore(self, text, record):
        exact = uncut(text, record["pieces"])
        if exact is not None and record["name"] in Toml(exact).data.get("mcp_servers", {}):
            return exact
        for chunk in record["chunks"]:
            sections = Toml(text).sections
            found = [s for s in sections if list(s["header"]) == chunk["after"]]  # () is the top of the file
            newline = "\r\n" if "\r\n" in text else "\n"
            block = chunk["text"].rstrip("\r\n") + newline
            if found and found[-1]["end"] < len(text.rstrip()):
                at = found[-1]["end"]
                text = text[:at] + (newline if at else "") + block + ("" if at else newline) + text[at:]
            else:
                text = self.append(text, block)
        return text

    def prune(self, text, containers):
        return text

    def show(self, item, value):
        return toml_section(item[-1], hide(value)).rstrip().split("\n")


def open_config(agent, path):
    return (TomlConfig if agent == "codex" else JsonConfig)(agent, path)


def agent_files(agent):
    """An agent's config files; one that is only a link to another of them is left out."""
    seen, out = set(), []
    for path in (home() / p for p in AGENTS[agent][1]):
        real = os.path.realpath(path)
        if real not in seen:
            seen.add(real)
            out.append(path)
    return out


def installed(agent):
    return any((home() / p).exists() for p in AGENTS[agent][1] + AGENTS[agent][2])


def expand(value, missing, dollar=False):
    """Fill ${VAR}, {env:VAR} and (Gemini) $VAR from this shell; unset names are collected in `missing`."""
    def one(m):
        name = m.group("a") or m.group("b") or m.group("c")
        if name in os.environ:
            return os.environ[name]
        if m.group("default") is not None:
            return m.group("default")
        missing.append(name)
        return m.group(0)

    pattern = r"\$\{(?:env:)?(?P<a>\w+)(?::-(?P<default>[^}]*))?\}|\{env:(?P<b>\w+)\}|\$(?P<c>"
    return re.sub(pattern + (r"[A-Z_][A-Z0-9_]*)" if dollar else r"(?!))"), one, value)


def entry(agent, name, value, path):
    """One registered MCP server in a common shape."""
    missing = []

    def fill(text):
        return expand(str(text), missing, dollar=agent == "gemini")

    def text_map(raw):
        return {str(k): fill(v) for k, v in raw.items()} if isinstance(raw, dict) else {}

    def old_sse(address):
        try:
            return urlsplit(address).path.endswith("/sse")
        except ValueError:
            return False

    command, args = value.get("command"), value.get("args")
    if isinstance(command, list):
        command, args = (command[0] if command else ""), command[1:]
    args = args if isinstance(args, list) else [args] if args else []
    url_field = {"gemini": ("httpUrl", "url"), "antigravity": ("serverUrl", "url", "httpUrl")}.get(agent, ("url",))
    url = next((value[f] for f in url_field if isinstance(value.get(f), str)), "")
    url = fill(url)
    headers = text_map(value.get("headers"))
    if agent == "codex":
        headers = text_map(value.get("http_headers"))
        variables = value.get("env_http_headers")
        variables = list(variables.items()) if isinstance(variables, dict) else []
        bearer = value.get("bearer_token_env_var")
        for header, variable in variables + ([("Authorization", bearer)] if bearer else []):
            if isinstance(variable, str) and variable in os.environ:
                prefix = "Bearer " if header == "Authorization" and variable == bearer else ""
                headers[header] = prefix + os.environ[variable]
            else:
                missing.append(str(variable))
    kind = str(value.get("type", "")).lower()
    if command and not url:
        transport = "stdio"
    elif kind == "sse" or agent == "gemini" and "httpUrl" not in value and old_sse(url):
        transport = "sse"
    else:
        transport = "http"
    return {
        "name": name, "path": list(path), "transport": transport, "url": url,
        "headers": headers, "command": str(command or ""),
        "args": [fill(a) for a in args],
        "env": text_map(value.get("environment") if agent == "opencode" else value.get("env")),
        "disabled": value.get("enabled") is False or value.get("disabled") is True,
        "missing": sorted(set(missing)), "value": value,
    }


def plug_value(agent, url, key):
    auth = {"Authorization": "Bearer " + key}
    target = url + "/mcp"
    if agent == "claude-code":
        return {"type": "http", "url": target, "headers": auth}
    if agent == "codex":
        return {"url": target, "http_headers": auth, "tool_timeout_sec": CALL_TIMEOUT_S}
    if agent == "gemini":
        return {"httpUrl": target, "headers": auth}
    if agent == "antigravity":
        return {"serverUrl": target, "headers": auth}
    return {"type": "remote", "url": target, "enabled": True, "oauth": False, "headers": auth}


# ------------------------------------------------------------------ matching entries to plugged apps


def same_hosts(server_url):
    name = socket.gethostname().lower()
    host = (urlsplit(server_url).hostname or "").lower()
    hosts = LOOPBACK | {host, name, name.split(".")[0], name.split(".")[0] + ".local"}
    if host and not re.fullmatch(r"[\d.]+|.*:.*", host):
        hosts.add(host.split(".")[0])
    return hosts


def endpoint(url, hosts):
    """A comparable form of an address; every name of the server counts as the same host."""
    try:
        u = urlsplit(url)
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        return None
    if not u.hostname:
        return None
    host = u.hostname.lower()
    return ("server" if host in hosts else host, port, u.path.rstrip("/"), u.query)


def is_plugway(item, server_url):
    hosts = same_hosts(server_url)
    return bool(item["url"]) and endpoint(item["url"], hosts) == endpoint(server_url + "/mcp", hosts)


def same_args(theirs, mine):
    """The server sends an app's arguments with the secrets in them as •••, which stands for anything."""
    return len(theirs) == len(mine) and all(
        a == b or ("•••" in a and re.fullmatch(".*".join(map(re.escape, a.split("•••"))), b, re.DOTALL))
        for a, b in zip(theirs, mine))


def plugged_app(item, apps, server_url):
    hosts = same_hosts(server_url)
    for app in apps:
        if item["transport"] == "stdio":
            if app.get("transport") == "stdio" \
                    and os.path.basename(app.get("command", "")) == os.path.basename(item["command"]) \
                    and same_args(app.get("args") or [], item["args"]) \
                    and set(item["env"]) <= set(app.get("env_names") or []):
                return app
        elif app.get("transport") == "http" and app.get("url"):
            if endpoint(item["url"], hosts) == endpoint(app["url"], hosts):
                return app
    return None


# ------------------------------------------------------------------ scan


def address(item):
    if item["transport"] == "stdio":
        return " ".join([item["command"]] + hide_args(item["args"]))
    return hide_url(item["url"])


def report_entry(item, name):
    out = {"name": name, "transport": item["transport"], "url": item["url"], "command": item["command"],
           "args": item["args"], "env": item["env"], "auth": "none", "header_name": "", "key": "",
           "has_key": False, "why": "", "disabled": item["disabled"]}
    headers = item["headers"]
    main = next((h for h in headers if h.lower() == "authorization"), next(iter(headers), None))
    if main:
        value = headers[main]
        if main.lower() == "authorization" and value.lower().startswith("bearer "):
            out.update(auth="bearer", key=value[7:].strip())
        else:
            out.update(auth="header", header_name=main, key=value)
    if item["missing"]:  # never pass a ${PLACEHOLDER} on as if it were the value
        out["why"] = f"{', '.join(item['missing'])} isn't set in the shell that ran scan"
        unset = re.compile("|".join(rf"\b{re.escape(n)}\b" for n in item["missing"]))
        out["env"] = {k: v for k, v in item["env"].items() if not unset.search(v)}
        if unset.search(out["key"]):
            out["key"] = ""
    elif len(headers) > 1:
        out["why"] = f"only {main} is copied, not {', '.join(h for h in headers if h != main)}"
    elif item["transport"] == "sse":
        out["why"] = "it uses the old SSE transport, which Plugway doesn't speak"
    out["has_key"] = bool(out["key"] or out["env"])
    return out


def cmd_scan(a):
    config = load_config()
    server_url = config.get("server", "")
    apps, server = [], None
    if config.get("key") and config.get("scope") != "agent":
        server = Server(server_url, config["key"])
        apps = server.rest("GET", "/apps").get("apps") or []
    report = []
    for agent, (label, _, _) in AGENTS.items():
        for path in agent_files(agent):
            f = open_config(agent, path)
            if not f.exists:
                if os.path.lexists(path):
                    say(f"{label}  {tilde(path)}: a link to a file that isn't there")
                continue
            if f.error:
                say(f"{label}  {tilde(path)}: can't read it ({f.error})")
                continue
            say(f"{label}  {tilde(path)}" + (f"  (won't be changed: {f.locked})" if f.locked else ""))
            names, sent = set(), []
            for item in f.entries:
                name = item["name"]
                project = item["path"][1] if len(item["path"]) == 3 else None
                if name in names and project:
                    name = f"{name}@{os.path.basename(project)}"
                names.add(name)
                app = plugged_app(item, apps, server_url) if server else None
                if server_url and is_plugway(item, server_url):
                    status = "Plugway itself"
                elif app:
                    status = f"plugged in ({app['slug']})"
                else:
                    status = "not plugged in" if server else "found"
                extra = "  key" if item["headers"] or item["env"] else ""
                extra += f"  in {tilde(project)}" if project else ""
                extra += "  disabled" if item["disabled"] else ""
                say_line(f"  {name:<16} {address(item)}{extra}  · {status}")
                one = report_entry(item, name)
                if project:
                    one["project"] = tilde(project)
                sent.append(one)
            if not f.entries:
                say("  no MCP servers")
            report.append({"agent": agent, "path": tilde(path), "entries": sent})
    if not report:
        say("No agent config files found.")
        return 0
    say()
    if a.no_send:
        say("Nothing was sent (--no-send).")
    elif not server or config.get("scope") != "full":
        say("Nothing was sent: reporting needs a full key (plugway login).")
    else:
        system = {"darwin": "macos", "linux": "linux"}.get(sys.platform, sys.platform)
        server.rest("POST", "/import/report", {"name": this_computer(), "os": system, "agents": report})
        say("Sent to Plugway, keys included: it keeps them encrypted and forgets them after 24 hours.")
        say(f"Pick what to plug in at {server_url}/app/#/import, then run: plugway connect --all")
    return 0


# ------------------------------------------------------------------ connect, disconnect


def digest(data):
    return hashlib.sha256(data).hexdigest()


STATE_FIELDS = {"agent": str, "existed": bool, "wrote": str, "pristine": bool, "removed": list}


def load_state():
    path = home() / ".config" / "plugway" / "state.json"
    state = load_json(path, {"files": {}})
    files = state.get("files") if isinstance(state, dict) else None
    if not isinstance(files, dict) or not all(
            isinstance(r, dict) and {"backup", "added"} <= set(r)
            and all(isinstance(r.get(k), kind) for k, kind in STATE_FIELDS.items()) for r in files.values()):
        raise Fail(f"{tilde(path)} is damaged, so I can't tell what was changed before. The files from before are in "
                   f"{tilde(path.parent / 'backups')}. Move {path.name} away to start afresh.")
    return state


def backup(path, agent, data):
    folder = own_dir() / "backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    fd, name = tempfile.mkstemp(dir=str(folder), prefix=f"{agent}-{stamp}-", suffix="-" + path.name)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return name


def unchanged(f):
    try:
        now = f.path.read_bytes()
    except FileNotFoundError:
        return not f.exists
    return f.exists and now == f.raw


def plan_connect(f, url, key, apps, visible, projects, add=True):
    """What connect would do to one file: (new text, removed records, added info, notes, diff lines)."""
    text = f.text
    removed, notes, lines = [], [], []
    ours, left = None, 0
    for item in f.entries:
        if item["name"] == "plugway" and len(item["path"]) < 3:
            ours = item
            continue
        app = plugged_app(item, apps, url)
        if is_plugway(item, url):
            notes.append(f"{item['name']} also points at Plugway; left as it is")
        elif not app or item["disabled"]:
            continue
        elif len(item["path"]) == 3 and not projects:
            left += 1
        elif app.get("mode") == "disconnected" or app.get("state") == "disconnected":
            notes.append(f"{item['name']} stays: {app['name']} is disconnected in Plugway")
        elif app["slug"] not in visible:
            notes.append(f"{item['name']} stays: this key's profile doesn't include {app['name']}")
        else:
            text, record = f.remove(text, item)
            removed.append(record)
            lines += ["- " + line for line in f.show(item["path"] + [item["name"]], item["value"])]
    if left:
        notes.append(f"{left} plugged in entries in project folders left alone (--projects removes them too)")
    value = plug_value(f.agent, url, key)
    added = None
    current = ours["value"] if ours else None
    if add and (current is None or endpoint_of(f.agent, current) != (url + "/mcp", "Bearer " + key)):
        replaced = None
        if ours:
            text, replaced = f.remove(text, ours)
            lines += ["- " + line for line in f.show(ours["path"] + ["plugway"], ours["value"])]
        text, path, created = f.add(text, value)
        added = {"path": path, "created": created, "replaced": replaced, "url": url + "/mcp"}
        lines += ["+ " + line for line in f.show(path + ["plugway"], value)]
    return text, removed, added, notes, lines


def endpoint_of(agent, value):
    item = entry(agent, "plugway", value, ())
    return item["url"], item["headers"].get("Authorization")


def apply_connect(f, new_text, removed, added, state):
    data = f.data(new_text)
    key = str(f.path)
    old = state["files"].get(key)
    original = backup(f.path, f.agent, f.raw) if f.exists else None
    before = copy.deepcopy(state)
    if old:
        old["pristine"] = old["pristine"] and digest(f.raw) == old["wrote"]
        gone = {(tuple(r.get("path", ())), r["name"]) for r in removed}
        old["removed"] = [r for r in old["removed"] if (tuple(r.get("path", ())), r["name"]) not in gone] + removed
        if added:
            previous = old.get("added")
            if previous:  # keep what was there before Plugway ever wrote here
                added["replaced"] = previous["replaced"]
                added["created"] = previous["created"] or added["created"]
            old["added"] = added
        old["wrote"] = digest(data)
    else:
        state["files"][key] = {"agent": f.agent, "backup": original, "existed": f.exists, "wrote": digest(data),
                               "pristine": True, "removed": removed, "added": added}
    # The way back is saved first: a crash in between must not leave a changed file nobody can undo.
    save_private("state.json", state)
    try:
        if not unchanged(f):
            raise Fail(f"{tilde(f.path)} changed while I was working. Close {AGENTS[f.agent][0]} and run this again.")
        write_atomic(f.path, data)
    except (Fail, OSError):
        state.clear()
        state.update(before)
        save_private("state.json", state)
        raise


def pick_agents(names, everything):
    if everything:
        found = [a for a in AGENTS if installed(a)]
        if not found:
            raise Fail("No agent is set up on this computer. Name one: plugway connect claude-code")
        return found
    if not names:
        raise Fail("Name the agents (" + ", ".join(AGENTS) + ") or use --all.")
    out = []
    for name in names:
        agent = ALIASES.get(name, name)
        if agent not in AGENTS:
            raise Fail(f"Unknown agent {name}. Known: {', '.join(AGENTS)}.")
        out.append(agent)
    return list(dict.fromkeys(out))


def agent_key(a, config, agents):
    if a.key:
        return sys.stdin.readline().strip() if a.key == "-" else a.key.strip()
    saved = config.get("key")
    if not saved or config.get("scope") == "read":
        raise Fail("Give the agent its own key: --key pwk_… (make one under Agents in the web app).")
    if a.dry_run or a.yes:
        return saved
    if not sys.stdin.isatty():
        raise Fail("Give a key with --key pwk_…, or add --yes to use the saved one.")
    warning = " (a full key: the agent could also manage Plugway)" if config.get("scope") == "full" else ""
    who = ", ".join(AGENTS[x][0] for x in agents)
    if input(f"Give {who} the saved key {saved[:8]}…{warning}? [y/N] ").strip().lower() not in ("y", "yes"):
        raise Fail("Nothing changed. Make an agent key in the web app and pass it with --key.")
    return saved


def cmd_connect(a):
    config = load_config()
    url = clean_url(a.server) if a.server else config.get("server")
    if not url:
        raise Fail("Which server? Run plugway login first, or add --server http://<server>:8640")
    agents = pick_agents(a.agents, a.all)
    key = agent_key(a, config, agents)
    if not re.fullmatch(r"pwk_[A-Za-z0-9_\-]+", key):
        raise Fail("That doesn't look like a Plugway key (pwk_…).")
    agent_link = Server(url, key)
    if not agent_link.can_mcp():
        raise Fail("The server doesn't accept that key for agents. Make one under Agents in the web app.")
    visible = set(re.findall(r"^- ([\w-]+)", agent_link.tool("apps", {})[0], re.M))
    reader = Server(url, config["key"]) if config.get("key") and config.get("server") == url else agent_link
    apps, blind = [], not reader.can_rest()
    if not blind:
        apps = reader.rest("GET", "/apps").get("apps") or []
    state, failed = load_state(), False
    for agent in agents:
        label = AGENTS[agent][0]
        paths = [p for p in agent_files(agent) if os.path.lexists(p)] or agent_files(agent)[:1]
        files = [open_config(agent, p) for p in paths]
        editable = [f for f in files if not f.error and not f.locked]
        for f in files:
            if f.error or f.locked:
                say(f"{label}: not changing {tilde(f.path)}, {f.error or f.locked}.")
                failed = failed or not editable
                if f.locked and not editable:
                    value = plug_value(agent, url, "<your key>")
                    say(f'  Add this by hand: "plugway": {json.dumps(value)}')
        for index, f in enumerate(editable):
            try:
                add = agent != "opencode" or index == 0  # OpenCode merges its two files: one entry is enough
                text, removed, added, notes, lines = plan_connect(f, url, key, apps, visible, a.projects, add)
                f.read(text)
                if a.dry_run:
                    say(f"{label}  {tilde(f.path)}")
                    for line in lines or ["  nothing to change"]:
                        say_line("  " + line)
                elif text != f.text:
                    apply_connect(f, text, removed, added, state)
                    what = []
                    if removed:
                        what.append("took out " + ", ".join(r["name"] for r in removed))
                    if added:
                        what.append("replaced the old plugway entry" if added["replaced"] else "added plugway")
                    say_line(f"{label}: {' and '.join(what)} in {tilde(f.path)}")
                else:
                    say(f"{label}: already connected ({tilde(f.path)})")
                for note in notes:
                    say_line("  " + note)
            except (Fail, ValueError, OSError) as e:
                say(f"{label}: nothing changed in {tilde(f.path)}: {scrub(str(e))}")
                failed = True
    if blind:
        say("With only an agent key I can't tell which entries are plugged in, so none were taken out. "
            "Sign in with a full key to do that.")
    if a.dry_run:
        say("Dry run: nothing was changed.")
    else:
        say("Restart agents that are running so they see the change. Undo with: plugway disconnect <agent>")
    return 1 if failed else 0


def plan_disconnect(f, record):
    """Surgical undo on a file that changed since: returns (new text, notes)."""
    text, notes = f.text if f.exists else f.blank(), []
    added = record.get("added")
    if added:
        ours = next((e for e in f.entries if e["name"] == "plugway" and e["path"] == added["path"]), None)
        if ours and ours["url"] != added["url"]:
            notes.append("plugway now points somewhere else, so it stays")
        elif ours:
            text = f.remove(text, ours)[0]
    back = list(record["removed"])
    if added and added.get("replaced"):
        back.append(added["replaced"])  # taken out last, so put back first
    for item in reversed(back):
        where = item.get("path", ["mcp_servers"])
        if any(e["name"] == item["name"] and e["path"] == where for e in f.read(text)):
            old = f"; the old one is in {tilde(record['backup'])}" if record["backup"] else ""
            notes.append(f"{item['name']} is there again, so yours was kept{old}")
        else:
            text = f.restore(text, item)
    if added:
        text = f.prune(text, added["created"])
    return text, notes


def cmd_disconnect(a):
    state, failed = load_state(), False
    for agent in pick_agents(a.agents, a.all):
        label = AGENTS[agent][0]
        mine = [(p, r) for p, r in state["files"].items() if r["agent"] == agent]
        if not mine:
            say(f"{label}: nothing to put back.")
        for path, record in mine:
            f = open_config(agent, Path(path))
            try:
                if f.error or f.locked:
                    old = f". The file from before is {tilde(record['backup'])}" if record["backup"] else ""
                    raise Fail(f"{f.error or f.locked}{old}")
                notes = []
                if record["pristine"] and f.exists and digest(f.raw) == record["wrote"]:
                    before = Path(record["backup"]).read_bytes() if record["existed"] else None
                else:
                    text, notes = plan_disconnect(f, record)
                    f.read(text)
                    before = f.data(text)
                    if not record["existed"] and text.strip() in ("", "{}"):
                        before = None
                if a.dry_run:
                    say(f"{label}: would put back {', '.join(r['name'] for r in record['removed']) or 'nothing'}"
                        f" and remove plugway in {tilde(path)}")
                    continue
                if not unchanged(f):
                    raise Fail("it changed while I was working; run this again")
                if before is None:  # connect created it; a symlink that led there stays
                    Path(os.path.realpath(path)).unlink(missing_ok=True)
                else:
                    write_atomic(path, before)
                del state["files"][path]
                try:
                    save_private("state.json", state)
                except OSError as e:
                    notes.append(f"I couldn't save that in ~/.config/plugway/state.json: {e.strerror or e}")
                    failed = True
                names = ", ".join(r["name"] for r in record["removed"])
                say(f"{label}: {tilde(path)} is back to how it was" + (f" ({names} restored)" if names else ""))
                for note in notes:
                    say_line("  " + note)
            except (Fail, ValueError, OSError) as e:
                say(f"{label}: nothing changed in {tilde(path)}: {scrub(str(e))}")
                failed = True
    return 1 if failed else 0


# ------------------------------------------------------------------ the other commands


def cmd_login(a):
    url = clean_url(a.server)
    health = Server(url).rest("GET", "/health")
    if health.get("app") != "plugway":
        raise Fail(f"{url} is not a Plugway server.")
    key, email = a.key, a.email
    if key == "-":
        key = sys.stdin.readline().strip()
    if not key and not email:
        if not sys.stdin.isatty():
            raise Fail("Add --key pwk_… (or --email you@example.com with the password on stdin).")
        key = getpass.getpass("Key (pwk_…), or Enter to sign in with email and password: ").strip()
        if not key:
            email = input("Email: ").strip()
    if not key:
        password = getpass.getpass("Password: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\r\n")
        session = Server(url, Server(url).rest("POST", "/auth/login", {
            "email": email, "password": password, "device": "plugway CLI on " + this_computer()})["token"])
        try:
            key = session.rest("POST", "/keys", {"name": "cli on " + this_computer(), "scope": "full"})["token"]
        finally:
            session.rest("POST", "/auth/logout")
        say("Made a full key for this computer and signed the password session out again.")
    scope = Server(url, key).scope()
    if scope is None:
        raise Fail("The server doesn't accept that key.")
    save_private("cli.json", {"server": url, "key": key, "scope": scope})
    say(f"Signed in to {url} with {'an' if scope == 'agent' else 'a'} {scope} key. Saved in ~/.config/plugway/cli.json.")
    if scope == "agent":
        say("An agent key only does apps, find, describe and call.")
    return 0


def plugged_agents(server_url):
    out = []
    for agent, (label, _, _) in AGENTS.items():
        for path in agent_files(agent):
            if path.exists():
                f = open_config(agent, path)
                if any(is_plugway(e, server_url) for e in f.entries):
                    out.append(label)
                    break
    return out


def cmd_status(a):
    config = logged_in()
    server = Server(config["server"], config["key"])
    health = server.rest("GET", "/health")
    say(f"Server    {server.url}  Plugway {health.get('version', '?')}")
    say(f"Key       {config['key'][:8]}… ({config.get('scope', '?')})")
    say(f"Agents    {', '.join(plugged_agents(server.url)) or 'none on this computer'}")
    if config.get("scope") == "agent":
        server.initialize()
        say("Apps      (an agent key only sees: plugway apps)")
        return 0
    totals = server.rest("GET", "/apps").get("totals") or {}
    states = ", ".join(f"{totals[k]} {k}" for k in ("on", "asleep", "off", "down", "disconnected") if totals.get(k))
    say(f"Apps      {totals.get('apps', 0)}" + (f": {states}" if states else ""))
    waiting = server.rest("GET", "/approvals?status=pending").get("pending", 0)
    say(f"Waiting   {waiting} approval{'' if waiting == 1 else 's'}")
    return 0


def show_tool(name, arguments):
    text, failed = server_for("mcp").tool(name, arguments)
    say(text)
    if failed or text.startswith("FAILED:"):
        return 1
    return 3 if text.startswith("NOT DONE:") else 0


def cmd_call(a):
    if a.more:
        return show_tool("call", {"more": a.more})
    if not a.tool:
        raise Fail("Which tool? plugway call <app.tool> ['<json>']")
    raw = sys.stdin.read() if a.arguments == "-" else a.arguments or "{}"
    try:
        arguments = json.loads(raw)
    except ValueError:
        arguments = None
    if not isinstance(arguments, dict):
        raise Fail("The arguments must be one JSON object, for example '{\"query\": \"tax\"}'")
    request = {"tool": a.tool, "arguments": arguments}
    if a.reason:
        request["reason"] = a.reason
    return show_tool("call", request)


def cmd_find(a):
    request = {"query": " ".join(a.words)}
    if a.app:
        request["app"] = a.app
    if a.limit:
        request["limit"] = a.limit
    return show_tool("find_tools", request)


def cmd_power(a):
    server = server_for("write")
    body = {"on": a.command == "wake"}
    if a.confirm:
        body["confirm"] = True
    try:
        app = server.rest("POST", f"/apps/{quote(a.app, safe='')}/power", body)["app"]
    except ApiError as e:
        if e.status == 409 and not a.confirm:
            raise Fail(f"{e} To do it anyway, add --confirm.") from None
        raise
    say(f"{app.get('name', a.app)} is {app.get('state', '?')}.")
    return 0


def cmd_set(a):
    server = server_for("write")
    sets = server.rest("GET", "/sets").get("sets") or []
    found = [s for s in sets if str(s["name"]).lower() == a.name.lower() or str(s["id"]) == a.name]
    if not found:
        names = ", ".join(s["name"] for s in sets) or "there are none yet"
        raise Fail(f"No set called {a.name}. Sets: {names}.")
    done = server.rest("POST", f"/sets/{found[0]['id']}/switch", {"on": a.state == "on"})["set"]
    say(f"{done['name']} is {'on' if done.get('on') else 'off'}: {', '.join(done.get('apps') or [])}")
    return 0


def clock(iso):
    try:
        when = datetime.datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc)
        return when.astimezone().strftime("%H:%M:%S")
    except (TypeError, ValueError):
        return "--:--:--"


def call_line(c):
    size = f"{c['ms'] / 1000:.1f} s" if c.get("ms") is not None else ""
    line = f"{clock(c.get('at'))}  {c.get('agent') or '-':<16} {c.get('ref') or c.get('tool')}  {c.get('status')}  {size}"
    for extra in (c.get("args"), c.get("message"), c.get("note")):
        if extra:
            line += "  " + str(extra).replace("\n", " ")[:100]
    return line.rstrip()


def cmd_log(a):
    server = server_for("rest")
    query = "?limit=" + str(max(1, min(a.number, 200)))
    if a.app:
        query += "&app=" + quote(a.app, safe="")
    calls = server.rest("GET", "/calls" + query).get("calls") or []
    for c in reversed(calls):
        say_line(call_line(c))
    if not a.follow:
        if not calls:
            say("No calls yet.")
        return 0
    seen = {c["id"]: c.get("status") for c in calls}
    while True:
        time.sleep(a.every)
        try:
            latest = server.rest("GET", "/calls" + query).get("calls") or []
        except ApiError:
            raise
        except Fail as e:
            print(str(e), file=sys.stderr, flush=True)
            continue
        for c in reversed(latest):
            if c["id"] not in seen or seen[c["id"]] != c.get("status"):
                say_line(call_line(c))
            seen[c["id"]] = c.get("status")


def cmd_doctor(a):
    problems = []

    def check(ok, text):
        say(("ok       " if ok else "problem  ") + text)
        if not ok:
            problems.append(text)

    say(f"plugway {VERSION}, Python {sys.version.split()[0]}")
    config = load_config()
    url = config.get("server")
    if not url or not config.get("key"):
        check(False, "not signed in: run plugway login http://<server>:8640")
    else:
        path = home() / ".config" / "plugway" / "cli.json"
        check(path.stat().st_mode & 0o077 == 0, "cli.json is readable only by you (chmod 600 it otherwise)")
        try:
            health = Server(url).rest("GET", "/health")
            check(health.get("app") == "plugway", f"{url} answers: Plugway {health.get('version', '?')}")
            scope = Server(url, config["key"]).scope()
            check(scope is not None, f"saved key: {scope + ' key, accepted' if scope else 'refused'}")
        except Fail as e:
            check(False, str(e))
    state = load_state()["files"]
    for agent, (label, _, _) in AGENTS.items():
        for path in agent_files(agent):
            if not path.exists():
                if str(path) in state:
                    check(False, f"{label}: {tilde(path)} is gone since connect")
                continue
            f = open_config(agent, path)
            if f.error:
                check(False, f"{label}: can't read {tilde(path)} ({f.error})")
                continue
            ours = next((e for e in f.entries if e["name"] == "plugway" and len(e["path"]) < 3), None)
            if not ours:
                if str(path) in state and state[str(path)]["added"]:
                    check(False, f"{label}: the plugway entry is gone from {tilde(path)}; run connect again")
                else:
                    say(f"note     {label}: not connected ({tilde(path)})")
                continue
            target = ours["url"][:-4] if ours["url"].endswith("/mcp") else ours["url"]
            key = ours["headers"].get("Authorization", "")[7:]
            try:
                works = Server(target, key).can_mcp()
                check(works, f"{label}: connected, {'the key works' if works else 'the key is refused'}")
            except Fail as e:
                check(False, f"{label}: {e}")
            if path.stat().st_mode & 0o004:
                say(f"note     {tilde(path)} holds a key and other accounts on this computer can read it")
    say(f"{len(problems)} problem{'' if len(problems) == 1 else 's'}.")
    return 1 if problems else 0


def parser():
    p = argparse.ArgumentParser(prog="plugway", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="command", required=True, metavar="command")

    def add(name, run, help_text):
        s = sub.add_parser(name, help=help_text, description=help_text)
        s.set_defaults(run=run)
        return s

    s = add("login", cmd_login, "save the server and a key")
    s.add_argument("server")
    s.add_argument("--key", help="a pwk_ key, or - to read it from stdin")
    s.add_argument("--email", help="sign in with a password and make a key for this computer")
    add("status", cmd_status, "server, key, apps and approvals")
    add("apps", lambda a: show_tool("apps", {}), "one line per app")
    s = add("find", cmd_find, "find a tool by plain words")
    s.add_argument("words", nargs="+")
    s.add_argument("--app")
    s.add_argument("--limit", type=int)
    s = add("describe", lambda a: show_tool("describe_tools", {"tools": a.tools}), "a tool's description and schema")
    s.add_argument("tools", nargs="+", metavar="app.tool")
    s = add("call", cmd_call, "run a tool")
    s.add_argument("tool", nargs="?", metavar="app.tool")
    s.add_argument("arguments", nargs="?", help="a JSON object, or - to read it from stdin")
    s.add_argument("--reason", help="shown to the person when the tool asks first")
    s.add_argument("--more", help="the next part of a long answer")
    for name, text in (("wake", "switch an app on"), ("sleep", "switch an app off")):
        s = add(name, cmd_power, text)
        s.add_argument("app")
        s.add_argument("--confirm", action="store_true", help="even if other things use this app")
    s = add("set", cmd_set, "switch a task set")
    s.add_argument("name")
    s.add_argument("state", choices=("on", "off"))
    s = add("log", cmd_log, "recent calls")
    s.add_argument("-f", "--follow", action="store_true")
    s.add_argument("-n", "--number", type=int, default=20)
    s.add_argument("--app")
    s.add_argument("--every", type=float, default=2.0, help=argparse.SUPPRESS)
    s = add("scan", cmd_scan, "find your agents' MCP servers and report them")
    s.add_argument("--no-send", action="store_true", help="only list them")
    s = add("connect", cmd_connect, "point agents at Plugway")
    s.add_argument("agents", nargs="*", metavar="agent")
    s.add_argument("--all", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--projects", action="store_true", help="also clean Claude Code's per-project lists")
    s.add_argument("--key", help="the agent's pwk_ key, or - to read it from stdin")
    s.add_argument("--server")
    s.add_argument("--yes", action="store_true", help="use the saved key without asking")
    s = add("disconnect", cmd_disconnect, "put back what connect took out")
    s.add_argument("agents", nargs="*", metavar="agent")
    s.add_argument("--all", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    add("doctor", cmd_doctor, "check the server, the key and the agents")
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        return a.run(a)
    except Fail as e:
        print(plain(scrub(str(e))), file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print(file=sys.stderr)
        return 130
    except OSError as e:
        print(f"{e.strerror or e}: {tilde(e.filename) if e.filename else ''}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
