"""The vault (keys encrypted at rest with a key file in the data folder) and the redactor that keeps secrets out of
logs, errors and answers. Keys can be replaced or removed, never read back."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from cryptography.fernet import Fernet, InvalidToken

from .db import jdump

MASK = "•••"
MIN_KNOWN = 6           # shorter values would blank out ordinary words

_LAST = {"password", "passwd", "pwd", "passphrase", "passcode", "secret", "token", "apikey", "authorization", "credential",
         "credentials", "cookie", "otp"}
_PAIRS = {"api_key", "private_key", "access_key", "secret_key", "auth_key", "client_key", "signing_key", "encryption_key"}
_SHAPES = re.compile(
    r"\b(?:[a-z]{2,4}[ks]_[A-Za-z0-9_-]{16,}"                                 # pwk_, pws_ and the sibling apps' keys
    r"|(?:sk|pk|rk)[-_][A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}"
    r"|xox[abeprs]-[\w-]{10,}|AKIA[0-9A-Z]{16}|AIza[\w-]{30,}|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,})"
    r"|(?<=Bearer )[^\s\"']{8,}", re.ASCII)
_LOGIN = re.compile(r"(?<=://)[^/\s@\"']*:[^/\s@\"']+(?=@)")          # http://name:password@host
_FIELD = re.compile(r"([?&;])([\w.-]{1,60})=[^\s&;#\"']+")             # …?api_key=value


class Vault:
    def __init__(self, data: Path) -> None:
        p = data / "secret.key"
        try:
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "wb") as f:
                f.write(Fernet.generate_key())
        key = p.read_bytes().strip()
        self._f, self._key = Fernet(key), key

    def lock(self, value: str) -> str | None:
        return self._f.encrypt(value.encode()).decode() if value else None

    def open(self, value: str | None) -> str:
        if not value:
            return ""
        try:
            return self._f.decrypt(value.encode()).decode()
        except InvalidToken:
            return ""

    def lock_json(self, value: dict[str, str]) -> str | None:
        return self.lock(jdump(value)) if value else None

    def open_json(self, value: str | None) -> dict[str, str]:
        text = self.open(value)
        return json.loads(text) if text else {}

    def mark(self, value: Any) -> str:
        """A keyed hash of exact arguments: tells two calls apart without storing what was in them."""
        text = json.dumps(value, sort_keys=True, separators=(",", ":"))
        return hmac.new(self._key, text.encode(), hashlib.sha256).hexdigest()


def secret_name(name: str) -> bool:
    """Whether a field with this name holds a secret (password, api_key, accessToken…)."""
    parts = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(name)).lower().replace("-", "_").split("_")
    return parts[-1] in _LAST or "_".join(parts[-2:]) in _PAIRS


def secret_in_url(url: str) -> str | None:
    """The name of the part of an address that holds a key, or None."""
    try:
        u = urlsplit(url)
    except ValueError:
        return None
    if u.username or u.password:
        return "user name"
    return next((k for k, v in parse_qsl(u.query) if v and (secret_name(k) or _SHAPES.search(v))), None)


class Redactor:
    def __init__(self) -> None:
        self._known: dict[int, list[str]] = {}

    def know(self, app_id: int, values: list[str]) -> None:
        """Remember an app's own secrets, also as they look inside JSON, longest first."""
        real = {v for v in values if len(v) >= MIN_KNOWN}
        self._known[app_id] = sorted(real | {written(v)[1:-1] for v in real for written in (json.dumps, jdump)}, key=len, reverse=True)

    def forget(self, app_id: int) -> None:
        self._known.pop(app_id, None)

    def own(self, app_id: int, text: str) -> str:
        """Hides only the app's own secrets (for its answers, which may otherwise contain anything)."""
        for v in self._known.get(app_id, ()):
            text = text.replace(v, MASK)
        return text

    def own_in(self, app_id: int, value: Any) -> Any:
        """The same for every text inside JSON."""
        if isinstance(value, dict):
            return {self.own(app_id, k): self.own_in(app_id, v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.own_in(app_id, v) for v in value]
        return self.own(app_id, value) if isinstance(value, str) else value

    def scrub(self, text: str) -> str:
        """Hides every known secret and everything that is shaped like one."""
        for app_id in self._known:
            text = self.own(app_id, text)
        text = _SHAPES.sub(MASK, _LOGIN.sub(MASK, text))
        return _FIELD.sub(lambda m: f"{m[1]}{m[2]}={MASK}" if secret_name(m[2]) else m[0], text)

    def hide(self, value: Any) -> Any:
        """A copy of call arguments with the secrets hidden."""
        if isinstance(value, dict):
            return {self.scrub(str(k)): (MASK if secret_name(k) and v not in (None, "", True, False) else self.hide(v))
                    for k, v in value.items()}
        if isinstance(value, list):
            return [self.hide(v) for v in value]
        return self.scrub(value) if isinstance(value, str) else value

    def hide_args(self, args: list[str]) -> list[str]:
        """Command line arguments with what follows --token, --api-key=… and the like hidden."""
        return [f"{a[:len(a) - len(secret)]}{MASK}" if secret else self.scrub(a) for a, secret in zip(args, _secrets_among(args))]


def _secrets_among(args: list[str]) -> list[str]:
    """For each argument of a command the part that is a secret, or ""."""
    out: list[str] = []
    after = False
    for a in args:
        flag, eq, value = a.partition("=")
        secret = flag.startswith("-") and secret_name(flag.lstrip("-"))
        out.append(a if after else value if secret else "")
        after = secret and not eq
    return out


def secret_args(args: list[str]) -> list[str]:
    return [s for s in _secrets_among(args) if s]
