"""HTML-страницы сайта: /ru/..., /kk/... (язык в адресе — удобно для SEO)."""

from __future__ import annotations

import json
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from ..auth import current_user
from ..i18n import LANGS, pick, strings
from ..plans import has_feature
from ..tenancy import current_tenant
from .api_public import doctor_public, list_doctors, list_services, service_public

router = APIRouter()


def _ctx(request: Request, lang: str, page: str) -> dict:
    if lang not in LANGS:
        raise HTTPException(404)
    t = current_tenant(request)
    s = t["settings"]
    path = request.url.path
    other = {code: "/" + code + path[len(lang) + 1:] for code in LANGS}
    return {
        "request": request, "lang": lang, "t": strings(lang), "page": page, "tenant": t,
        "brand": s.get(f"brand_{lang}") or t["name"],
        "s": {k[:-3]: v for k, v in s.items() if k.endswith("_" + lang)} | s,
        "lang_urls": other, "user": current_user(request, t),
        "features": {f: has_feature(t, f) for f in ("photo_consult", "ai_assistant", "recovery", "documents")},
        "i18n_json": json.dumps(strings(lang), ensure_ascii=False),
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


@router.get("/admin")
def admin_page(request: Request):
    t = current_tenant(request)
    resp = request.app.state.templates.TemplateResponse(request, "admin.html", {
        "brand": t["settings"].get("brand_ru") or t["name"]})
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@router.get("/{lang}/")
def home(request: Request, lang: str):
    ctx = _ctx(request, lang, "home")
    db = request.app.state.db
    services = [service_public(x, lang) for x in list_services(db, ctx["tenant"])]
    groups: dict[str, list] = {}
    for svc in services:
        groups.setdefault(svc["category"], []).append(svc)
    ctx.update(services=services, service_groups=groups,
               doctors=[doctor_public(d, lang) for d in list_doctors(db, ctx["tenant"])])
    return render(request, "home.html", ctx)


@router.get("/{lang}/booking")
def booking_page(request: Request, lang: str):
    return render(request, "booking.html", _ctx(request, lang, "booking"))


@router.get("/{lang}/login")
def login_page(request: Request, lang: str):
    ctx = _ctx(request, lang, "login")
    if ctx["user"] and ctx["user"]["role"] == "client":
        return RedirectResponse(f"/{lang}/cabinet", 302)
    return render(request, "login.html", ctx)


@router.get("/{lang}/cabinet")
def cabinet_page(request: Request, lang: str):
    ctx = _ctx(request, lang, "cabinet")
    if not ctx["user"] or ctx["user"]["role"] != "client":
        q = request.url.query
        nxt = "cabinet" + ("?" + q if q and len(q) < 100 else "")
        return RedirectResponse(f"/{lang}/login?next={quote(nxt, safe='')}", 302)
    return render(request, "cabinet.html", ctx)


@router.get("/{lang}/consultation")
def consultation_page(request: Request, lang: str):
    ctx = _ctx(request, lang, "consultation")
    if not ctx["features"]["photo_consult"]:
        raise HTTPException(404)
    if ctx["user"] and ctx["user"]["role"] != "client":
        ctx["user"] = None  # сотрудник видит форму как гость
    db = request.app.state.db
    ctx.update(services=[service_public(x, lang) for x in list_services(db, ctx["tenant"])],
               doctors=[doctor_public(d, lang) for d in list_doctors(db, ctx["tenant"])])
    return render(request, "consultation.html", ctx)


@router.get("/{lang}/implants")
def implants_page(request: Request, lang: str):
    from .. import medcard
    ctx = _ctx(request, lang, "implants")
    if not ctx["user"] or ctx["user"]["role"] != "client":
        return RedirectResponse(f"/{lang}/login", 302)
    db = request.app.state.db
    ctx["implants"] = [medcard.implant_out(r, lang) for r in medcard.implants_of(db, ctx["tenant"], ctx["user"]["id"])]
    resp = render(request, "implants.html", ctx)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@router.get("/{lang}/doc/{kind}/{doc_id}")
def document_page(request: Request, lang: str, kind: str, doc_id: int):
    """Печатная версия сметы или согласия: для пациента-владельца и сотрудников."""
    import json
    ctx = _ctx(request, lang, "document")
    u, t = ctx["user"], ctx["tenant"]
    if kind not in ("estimate", "consent") or not ctx["features"]["documents"]:
        raise HTTPException(404)
    if not u:
        return RedirectResponse(f"/{lang}/login", 302)
    db = request.app.state.db
    table = "estimates" if kind == "estimate" else "consents"
    d = db.one(f"SELECT x.*, c.name AS client_name, c.login AS client_phone, dr.name_ru AS doctor_ru, dr.name_kk AS doctor_kk "
               f"FROM {table} x JOIN users c ON c.id = x.client_id LEFT JOIN doctors dr ON dr.id = x.doctor_id "
               f"WHERE x.id = ? AND x.tenant_id = ?", doc_id, t["id"])
    ok = d and (u["role"] == "admin"
                or (u["role"] == "client" and d["client_id"] == u["id"] and (kind == "consent" or d["status"] != "draft"))
                or (u["role"] == "surgeon" and (d["doctor_id"] == u["doctor_id"] or d["created_by"] == u["id"])))
    if not ok:
        raise HTTPException(404)
    d = dict(d)
    d["doctor"] = (d["doctor_kk"] if lang == "kk" and d["doctor_kk"] else d["doctor_ru"]) or ""
    if kind == "estimate":
        d["items"] = json.loads(d["items"])
    ctx.update(kind=kind, doc=d)
    resp = render(request, "document.html", ctx)
    resp.headers["Cache-Control"] = "private, no-store"
    return resp
