"""Точка входа: ``uvicorn app.main:app --reload``."""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .db import Database
from . import assistant, consult, documents, medcard, recovery, reports, video, waitlist
from .routes import api_admin, api_assistant, api_consult, api_documents, api_medcard, api_public, api_recovery, api_reports, api_waitlist, pages
from .seed import seed_demo

BASE = Path(__file__).resolve().parent


def fmt_price(value: int) -> str:
    return f"{value:,}".replace(",", " ")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Недельный отчёт в Telegram (если подключён) — фоновая проверка.
    task = asyncio.create_task(reports.weekly_loop(app))
    yield
    task.cancel()


def create_app(db_path: str | None = None, seed: bool = True) -> FastAPI:
    app = FastAPI(title="Clinic SaaS", docs_url="/api/docs", redoc_url=None, lifespan=lifespan)
    app.state.db = Database(db_path)
    assistant.ensure_schema(app.state.db)
    consult.ensure_schema(app.state.db)
    recovery.ensure_schema(app.state.db)
    medcard.ensure_schema(app.state.db)
    documents.ensure_schema(app.state.db)
    video.ensure_schema(app.state.db)
    waitlist.ensure_schema(app.state.db)
    assistant.cleanup(app.state.db)
    app.state.ai_client = assistant.make_client()  # None без ANTHROPIC_API_KEY → упрощённый режим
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
        return resp

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # не показываем трейсы наружу
        return JSONResponse({"detail": {"code": "server_error", "message": "Ошибка сервера"}}, 500)

    @app.get("/health", include_in_schema=False)
    def health():
        return {"ok": True}

    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
    media = api_admin.media_dir()
    media.mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=media), name="media")  # только публичные фото врачей
    app.include_router(api_public.router)
    app.include_router(api_admin.router)
    app.include_router(api_assistant.router)
    app.include_router(api_consult.router)
    app.include_router(api_recovery.router)
    app.include_router(api_medcard.router)
    app.include_router(api_documents.router)
    app.include_router(api_waitlist.router)
    app.include_router(api_reports.router)
    app.include_router(pages.router)
    return app


app = create_app()
