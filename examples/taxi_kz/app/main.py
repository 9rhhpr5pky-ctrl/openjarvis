"""Точка входа: ``uvicorn app.main:app --reload``."""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import geo, simulator
from .db import Database
from .routes import api_dispatch, api_driver, api_passenger, pages
from .seed import seed_demo

BASE = Path(__file__).resolve().parent


def fmt_price(value) -> str:
    return f"{int(value or 0):,}".replace(",", " ")


def create_app(db_path: str | None = None, seed: bool = True, bots: bool | None = None) -> FastAPI:
    if bots is None:
        bots = os.environ.get("DEMO_BOTS", "1") == "1"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(simulator.run(app.state.db)) if bots else None
        yield
        if task:
            task.cancel()

    app = FastAPI(title="Jolda Taxi", docs_url="/api/docs", redoc_url=None, lifespan=lifespan)
    app.state.db = Database(db_path)
    app.state.geo = geo.make_provider(app.state.db)
    if seed and os.environ.get("SEED_DEMO", "1") == "1":
        seed_demo(app.state.db)
    templates = Jinja2Templates(directory=BASE / "templates")
    templates.env.filters["price"] = fmt_price
    app.state.templates = templates

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("Permissions-Policy", "geolocation=(self)")
        return resp

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # не показываем трейсы наружу
        if isinstance(exc, HTTPException):
            return JSONResponse({"detail": exc.detail}, exc.status_code)
        return JSONResponse({"detail": {"code": "server_error", "message": "Ошибка сервера"}}, 500)

    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
    app.include_router(api_passenger.router)
    app.include_router(api_driver.router)
    app.include_router(api_dispatch.router)
    app.include_router(pages.router)
    return app


app = create_app()
