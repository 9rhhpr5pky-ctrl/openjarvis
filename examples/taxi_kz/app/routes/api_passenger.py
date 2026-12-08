"""API пассажира: города, расчёт цены, вход по SMS, заказы."""

from __future__ import annotations

import os

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from .. import orders
from ..auth import (SESSION_COOKIE, RateLimiter, check_otp, client_ip, create_session,
                    current_user, destroy_session, issue_otp, normalize_phone, require_user,
                    set_session_cookie, verify_password)
from ..i18n import pick
from ..sms import send_sms
from .common import fail, order_error

router = APIRouter(prefix="/api")

otp_phone_limiter = RateLimiter(limit=5, window=3600)
otp_ip_limiter = RateLimiter(limit=20, window=3600)
login_limiter = RateLimiter(limit=10, window=600)
order_limiter = RateLimiter(limit=20, window=3600)
# Поиск адресов тратит платную квоту 2GIS — ограничиваем частоту с одного IP.
geo_limiter = RateLimiter(limit=120, window=60)


class Point(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class QuoteIn(BaseModel):
    city_id: int
    from_lat: float = Field(ge=-90, le=90)
    from_lng: float = Field(ge=-180, le=180)
    to_lat: float | None = Field(None, ge=-90, le=90)
    to_lng: float | None = Field(None, ge=-180, le=180)


class OrderIn(QuoteIn):
    tariff: str
    from_addr: str = Field(min_length=1, max_length=200)
    to_addr: str = Field("", max_length=200)
    payment: str = "cash"
    comment: str = Field("", max_length=300)


class OtpIn(BaseModel):
    phone: str


class VerifyIn(BaseModel):
    phone: str
    code: str = Field(min_length=4, max_length=6)
    name: str = Field("", max_length=60)


class LoginIn(BaseModel):
    login: str
    password: str


class RateIn(BaseModel):
    stars: int = Field(ge=1, le=5)
    comment: str = Field("", max_length=300)


def _user_public(u: dict | None) -> dict | None:
    if not u:
        return None
    return {k: u[k] for k in ("id", "role", "login", "name", "park_id", "city_id", "lang")}


# --- Справочники ------------------------------------------------------------

@router.get("/cities")
def api_cities(request: Request, lang: str = "ru"):
    rows = request.app.state.db.all("SELECT * FROM cities WHERE active = 1 ORDER BY id")
    return [{"id": c["id"], "slug": c["slug"], "name": pick(c, "name", lang),
             "lat": c["lat"], "lng": c["lng"]} for c in rows]


@router.get("/places")
def api_places(request: Request, city_id: int, lang: str = "ru", q: str = ""):
    rows = request.app.state.db.all("SELECT * FROM places WHERE city_id = ? ORDER BY id", city_id)
    q = q.strip().lower()
    out = [{"name": pick(p, "name", lang), "lat": p["lat"], "lng": p["lng"]} for p in rows]
    return [p for p in out if q in p["name"].lower()] if q else out


@router.post("/quote")
def api_quote(request: Request, body: QuoteIn, lang: str = "ru"):
    try:
        geo_limiter.check(client_ip(request))
        return orders.quote(request.app.state.db, body.city_id, body.from_lat, body.from_lng,
                            body.to_lat, body.to_lng, lang, geo=request.app.state.geo)
    except orders.OrderError as e:
        order_error(e)


@router.get("/geo/suggest")
def api_geo_suggest(request: Request, city_id: int, q: str = "", lang: str = "ru"):
    """Подсказки адресов и мест в городе (2GIS или популярные места из базы)."""
    q = q.strip()[:100]
    if len(q) < 2:
        return []
    geo_limiter.check(client_ip(request))
    try:
        city = orders.get_city(request.app.state.db, city_id)
    except orders.OrderError as e:
        order_error(e)
    return [p.as_dict() for p in request.app.state.geo.suggest(city, q, lang)]


@router.get("/geo/reverse")
def api_geo_reverse(request: Request, lat: float, lng: float, lang: str = "ru"):
    """Адрес по точке на карте; ``null``, если определить не удалось."""
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        fail("bad_point", "Неверные координаты")
    geo_limiter.check(client_ip(request))
    return {"address": request.app.state.geo.reverse(lat, lng, lang)}


# --- Вход -------------------------------------------------------------------

@router.post("/auth/otp")
def api_send_otp(request: Request, body: OtpIn):
    phone = normalize_phone(body.phone)
    if not phone:
        fail("bad_phone", "Введите казахстанский номер мобильного: +7 7XX XXX XX XX")
    otp_ip_limiter.check(client_ip(request))
    otp_phone_limiter.check(phone)
    code = issue_otp(request.app.state.db, phone)
    demo = os.environ.get("DEMO_SMS", "1") == "1"
    if not demo:
        send_sms(phone, f"Код входа: {code}. Никому не сообщайте его.")
    return {"sent": True, "phone": phone, "demo_code": code if demo else None}


@router.post("/auth/verify")
def api_verify_otp(request: Request, response: Response, body: VerifyIn):
    db = request.app.state.db
    phone = normalize_phone(body.phone)
    if not phone:
        fail("bad_phone", "Неверный номер телефона")
    login_limiter.check(client_ip(request))
    if not check_otp(db, phone, body.code):
        fail("bad_code", "Неверный или просроченный код", 401)
    user = db.one("SELECT * FROM users WHERE login = ?", phone)
    if user and user["role"] != "passenger":
        fail("role_conflict", "Этот номер принадлежит водителю: войдите в приложение водителя", 409)
    if not user:
        uid = db.run("INSERT INTO users(role, login, name) VALUES ('passenger', ?, ?)",
                     phone, body.name.strip())
        user = db.one("SELECT * FROM users WHERE id = ?", uid)
    elif body.name.strip() and not user["name"]:
        db.run("UPDATE users SET name = ? WHERE id = ?", body.name.strip(), user["id"])
    set_session_cookie(response, create_session(db, user["id"]))
    return {"user": _user_public(user)}


@router.post("/auth/login")
def api_login(request: Request, response: Response, body: LoginIn):
    """Вход по паролю — для водителей, диспетчеров парков и администраторов."""
    db = request.app.state.db
    login_limiter.check(client_ip(request))
    login = normalize_phone(body.login) or body.login.strip().lower()
    user = db.one("SELECT * FROM users WHERE login = ? AND active = 1 AND role != 'passenger'", login)
    if not user or not verify_password(body.password, user["password_hash"]):
        fail("bad_login", "Неверный логин или пароль", 401)
    set_session_cookie(response, create_session(db, user["id"]))
    return {"user": _user_public(user)}


@router.post("/auth/logout")
def api_logout(request: Request, response: Response):
    destroy_session(request.app.state.db, request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@router.get("/me")
def api_me(request: Request):
    return {"user": _user_public(current_user(request))}


# --- Заказы пассажира -------------------------------------------------------

@router.post("/orders")
def api_create_order(request: Request, body: OrderIn, lang: str = "ru"):
    user = require_user(request, {"passenger"})
    order_limiter.check(str(user["id"]))
    db = request.app.state.db
    if (body.to_lat is None) != (body.to_lng is None):
        fail("bad_point", "Неполные координаты назначения")
    try:
        o = orders.create_order(
            db, city_id=body.city_id, tariff=body.tariff, from_addr=body.from_addr,
            from_lat=body.from_lat, from_lng=body.from_lng, to_addr=body.to_addr,
            to_lat=body.to_lat, to_lng=body.to_lng, phone=user["login"], name=user["name"],
            passenger_id=user["id"], payment=body.payment, comment=body.comment,
            geo=request.app.state.geo)
    except orders.OrderError as e:
        order_error(e)
    return orders.order_view(db, o, lang)


@router.get("/orders/current")
def api_current_order(request: Request, lang: str = "ru"):
    user = require_user(request, {"passenger"})
    db = request.app.state.db
    orders.expire_stale(db)
    o = orders.active_order_for_passenger(db, user["id"])
    return {"order": orders.order_view(db, o, lang) if o else None}


@router.get("/orders/history")
def api_history(request: Request, lang: str = "ru"):
    user = require_user(request, {"passenger"})
    db = request.app.state.db
    rows = db.all("SELECT * FROM orders WHERE passenger_id = ? ORDER BY id DESC LIMIT 30", user["id"])
    return [orders.order_view(db, o, lang) for o in rows]


def _own_order(request: Request, order_id: int) -> tuple[dict, dict]:
    user = require_user(request, {"passenger"})
    try:
        o = orders.get_order(request.app.state.db, order_id)
    except orders.OrderError as e:
        order_error(e)
    if o["passenger_id"] != user["id"]:
        fail("not_found", "Заказ не найден", 404)
    return user, o


@router.get("/orders/{order_id}")
def api_order(request: Request, order_id: int, lang: str = "ru"):
    _, o = _own_order(request, order_id)
    return orders.order_view(request.app.state.db, o, lang)


@router.post("/orders/{order_id}/cancel")
def api_cancel(request: Request, order_id: int, lang: str = "ru"):
    user, _ = _own_order(request, order_id)
    db = request.app.state.db
    try:
        return orders.order_view(db, orders.cancel(db, order_id, "passenger", user), lang)
    except orders.OrderError as e:
        order_error(e)


@router.post("/orders/{order_id}/rate")
def api_rate(request: Request, order_id: int, body: RateIn, lang: str = "ru"):
    user, _ = _own_order(request, order_id)
    db = request.app.state.db
    try:
        return orders.order_view(db, orders.rate(db, user, order_id, body.stars, body.comment), lang)
    except orders.OrderError as e:
        order_error(e)
