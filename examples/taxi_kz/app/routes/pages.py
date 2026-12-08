"""HTML-страницы: /ru/... и /kk/...

* ``/{lang}/``         — приложение пассажира (карта + заказ)
* ``/{lang}/driver``   — приложение водителя
* ``/{lang}/dispatch`` — панель таксопарка / диспетчера
* ``/{lang}/staff``    — вход для водителей и сотрудников
"""

from __future__ import annotations

import json
import os

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from ..auth import current_user
from ..i18n import LANGS, strings

router = APIRouter()


def _ctx(request: Request, lang: str, page: str) -> dict:
    if lang not in LANGS:
        raise HTTPException(404)
    path = request.url.path
    return {
        "request": request, "lang": lang, "t": strings(lang), "page": page,
        "lang_urls": {code: "/" + code + path[len(lang) + 1:] for code in LANGS},
        "user": current_user(request),
        "i18n_json": json.dumps(strings(lang), ensure_ascii=False),
        "geo_json": json.dumps(map_config(request), ensure_ascii=False),
    }


def map_config(request: Request) -> dict:
    """Настройки карты для браузера. Ключ 2GIS сюда не попадает — он только на сервере."""
    return {
        "provider": request.app.state.geo.name,
        "tiles": os.environ.get("MAP_TILES_URL", "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"),
        "attribution": os.environ.get("MAP_TILES_ATTRIBUTION", "&copy; OpenStreetMap"),
    }


def render(request: Request, name: str, ctx: dict):
    resp = request.app.state.templates.TemplateResponse(request, name, ctx)
    resp.set_cookie("lang", ctx["lang"], max_age=365 * 86400, samesite="lax")
    return resp


@router.get("/")
def root(request: Request):
    lang = request.cookies.get("lang")
    if lang not in LANGS:
        accept = request.headers.get("accept-language", "")
        lang = "kk" if accept.lower().startswith("kk") else "ru"
    return RedirectResponse(f"/{lang}/", 302)


@router.get("/{lang}/")
def passenger_app(request: Request, lang: str):
    return render(request, "passenger.html", _ctx(request, lang, "passenger"))


@router.get("/{lang}/staff")
def staff_login(request: Request, lang: str):
    ctx = _ctx(request, lang, "staff")
    u = ctx["user"]
    if u and u["role"] == "driver":
        return RedirectResponse(f"/{lang}/driver", 302)
    if u and u["role"] in ("park", "admin"):
        return RedirectResponse(f"/{lang}/dispatch", 302)
    return render(request, "staff_login.html", ctx)


@router.get("/{lang}/driver")
def driver_app(request: Request, lang: str):
    ctx = _ctx(request, lang, "driver")
    if not ctx["user"] or ctx["user"]["role"] != "driver":
        return RedirectResponse(f"/{lang}/staff", 302)
    return render(request, "driver.html", ctx)


@router.get("/{lang}/dispatch")
def dispatch_panel(request: Request, lang: str):
    ctx = _ctx(request, lang, "dispatch")
    if not ctx["user"] or ctx["user"]["role"] not in ("park", "admin"):
        return RedirectResponse(f"/{lang}/staff", 302)
    return render(request, "dispatch.html", ctx)
