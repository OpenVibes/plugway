"""The FastAPI app: REST under /api/v1, MCP at /mcp, the web app at /app/, the landing page at /, and the files the CLI
and the power helper are installed from."""

from __future__ import annotations

import importlib
import pkgutil
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Callable

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Mount, Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import __path__ as PACKAGE
from . import __version__
from .api_page import api_page
from .config import Settings
from .core import ControlMaker, Core
from .db import PlugwayError
from .guard import Guard

HERE = Path(__file__).parent
CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; "
       "base-uri 'self'; form-action 'self'")
PLACEHOLDER = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Plugway</title><h1>Plugway</h1><p>Every tool, one plug. The server is running, but this page isn't installed.</p>
<p><a href="/app/">Open the app</a> · <a href="/api/docs">API</a></p>"""


class Site(StaticFiles):
    """Static files from a folder that may not be there yet."""

    def __init__(self, directory: Path) -> None:
        super().__init__(directory=directory, html=True, check_dir=False)
        self.root = directory
        self.config_checked = True          # Starlette would raise an error for a missing folder

    async def get_response(self, path: str, scope: Scope) -> Any:
        if not (self.root / "index.html").is_file():
            return HTMLResponse(PLACEHOLDER)
        return await super().get_response(path, scope)


class SafeHeaders:
    """Security headers on every answer. Written as plain ASGI so live event streams pass through untouched."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"]

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                h = MutableHeaders(scope=message)
                h.setdefault("X-Content-Type-Options", "nosniff")
                h.setdefault("Referrer-Policy", "no-referrer")
                h.setdefault("Cache-Control", "no-store" if path.startswith("/api/v1/") else "no-cache")
                h.setdefault("Content-Security-Policy", CSP)
            await send(message)

        await self.app(scope, receive, with_headers)


def routers() -> list[Any]:
    """The `router` of every routes_*.py in the package, so a new file is all a new part of the API needs."""
    names = sorted(m.name for m in pkgutil.iter_modules(PACKAGE) if m.name.startswith("routes_"))
    return [importlib.import_module(f"{__package__}.{n}").router for n in names]


def create_app(settings: Settings | None = None, control: ControlMaker | None = None, clock: Callable[[], float] = time.time,
               http: Any = None) -> FastAPI:
    """`control` makes another Power from (apps, upstream, prefs); `http` is another httpx client for reaching the apps."""
    core = Core(settings or Settings.from_env(), control, clock, http)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await core.start()
        yield
        await core.close()

    app = FastAPI(title="Plugway", version=__version__, docs_url=None, redoc_url=None, openapi_url="/api/openapi.json", lifespan=lifespan)
    app.state.core = core
    for r in routers():
        app.include_router(r, prefix="/api/v1")

    @app.exception_handler(PlugwayError)
    async def _known(_: Request, e: PlugwayError) -> JSONResponse:
        return JSONResponse({"detail": core.redactor.scrub(e.detail)}, status_code=e.status)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, e: RequestValidationError) -> JSONResponse:
        first = e.errors()[0] if e.errors() else {}
        where = ".".join(str(x) for x in first.get("loc", ())[1:])
        return JSONResponse({"detail": f"{where + ': ' if where else ''}{first.get('msg', 'That request is not valid')}."}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, e: StarletteHTTPException) -> JSONResponse:
        return JSONResponse({"detail": "There is nothing at this address." if e.status_code == 404 else str(e.detail)}, status_code=e.status_code,
                            headers=getattr(e, "headers", None))

    @app.get("/api/v1/health", tags=["health"])
    async def health() -> dict[str, Any]:
        return {"app": "plugway", "version": __version__, "ok": True}

    def script(name: str) -> Callable[[], FileResponse]:
        return lambda: FileResponse(HERE / "client" / name, media_type="text/x-python; charset=utf-8")

    app.get("/cli.py", include_in_schema=False)(script("plugway.py"))
    app.get("/power.py", include_in_schema=False)(script("power.py"))

    @app.get("/api/docs", include_in_schema=False)
    async def docs() -> HTMLResponse:
        return HTMLResponse(api_page(app.openapi()))

    @app.get("/app", include_in_schema=False)
    async def to_app() -> RedirectResponse:
        return RedirectResponse("/app/")

    for path in ("/mcp", "/mcp/"):
        app.router.routes.append(Route(path, endpoint=core.mcp, include_in_schema=False))
    app.router.routes.append(Mount("/app", app=Site(HERE / "web" / "app"), name="web"))
    if (landing := HERE / "web" / "landing").is_dir():
        app.router.routes.append(Mount("/", app=Site(landing), name="landing"))
    else:                                       # only a deployed server has the landing page
        app.get("/", include_in_schema=False)(lambda: RedirectResponse("/app/"))
    app.add_middleware(Guard, state=core)
    app.add_middleware(SafeHeaders)
    return app
