"""Talks to the power helper (`plugway-power` on the host) over its unix socket: one JSON object per line each way.

Every question uses a connection of its own, so a helper that was restarted is simply there again the next time."""

from __future__ import annotations

import asyncio
import json
from contextlib import suppress
from pathlib import Path
from typing import Any

from .wire import AppError

LINE_MAX = 1 << 20
CONNECT_S = 3.0
# a little longer than the helper gives docker and systemd, so that its own explanation arrives first
LIMITS = {"list": 20.0, "status": 20.0, "start": 190.0, "stop": 100.0}


class HelperGone(AppError):
    """Nobody could be asked. `why` is a sentence about the helper itself, `detail` one about the app."""

    def __init__(self, why: str) -> None:
        super().__init__("Plugway can't reach the power helper on the server.")
        self.why = why


class HelperRefused(AppError):
    """The helper answered, and it was a no."""


class Helper:
    def __init__(self, socket: str) -> None:
        self.path = None if socket == "off" else Path(socket)

    async def _ask(self, op: str, unit: str, limit: float) -> dict[str, Any]:
        if self.path is None:
            raise HelperGone("It isn't set up.")
        writer = None
        try:
            async with asyncio.timeout(CONNECT_S):
                reader, writer = await asyncio.open_unix_connection(str(self.path), limit=LINE_MAX)
            async with asyncio.timeout(limit):
                writer.write(json.dumps({"op": op, **({"unit": unit} if unit else {})}).encode() + b"\n")
                await writer.drain()
                line = await reader.readline()
            answer = json.loads(line) if line else None
        except TimeoutError:
            raise HelperGone("It didn't answer in time.") from None
        except FileNotFoundError:
            raise HelperGone("Its socket isn't there.") from None
        except PermissionError:
            raise HelperGone("Plugway isn't allowed to open its socket. Both must run as the same user.") from None
        except ConnectionRefusedError:
            raise HelperGone("Its socket is there, but nobody listens.") from None
        except OSError as e:
            raise HelperGone(f"The connection broke ({e.strerror or type(e).__name__}).") from None
        except ValueError:
            raise HelperGone("It said something Plugway doesn't understand.") from None
        finally:
            if writer:
                writer.close()
                with suppress(OSError):
                    await writer.wait_closed()
        if not isinstance(answer, dict):
            raise HelperGone("It stopped before it answered.")
        if not answer.get("ok"):
            why = str(answer.get("error") or "The power helper didn't say why.").strip()[:400]
            raise HelperRefused(why if why[-1:] in ".!?…" else f"{why}.")
        return answer

    async def units(self, limit: float = LIMITS["list"]) -> list[dict[str, Any]]:
        """[{id, name, kind, state}] of everything it may switch."""
        found = (await self._ask("list", "", limit)).get("units")
        return [u for u in found if isinstance(u, dict) and u.get("id")] if isinstance(found, list) else []

    async def status(self, unit: str) -> str:
        """running, stopped, partial or unknown."""
        return str((await self._ask("status", unit, LIMITS["status"])).get("state") or "unknown")

    async def start(self, unit: str) -> None:
        await self._ask("start", unit, LIMITS["start"])

    async def stop(self, unit: str) -> None:
        await self._ask("stop", unit, LIMITS["stop"])
