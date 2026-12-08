"""Панель диспетчера: таксопарк видит свои машины и заказы города, принимает
заказы по телефону и назначает водителя. Администратор платформы видит всех."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from .. import orders, pricing
from ..auth import normalize_phone, require_user
from ..i18n import pick
from .api_passenger import QuoteIn
from .common import fail, order_error

router = APIRouter(prefix="/api/dispatch")


class PhoneOrderIn(QuoteIn):
    phone: str
    name: str = Field("", max_length=60)
    tariff: str
    from_addr: str = Field(min_length=1, max_length=200)
    to_addr: str = Field("", max_length=200)
    payment: str = "cash"
    comment: str = Field("", max_length=300)


class AssignIn(BaseModel):
    driver_id: int


def _staff(request: Request) -> dict:
    return require_user(request, {"park", "admin"})


def _city(user: dict, city_id: int | None) -> int:
    # Диспетчер парка работает в городе своего парка; администратор — в любом.
    return city_id if (user["role"] == "admin" and city_id) else user["city_id"]


@router.get("/overview")
def api_overview(request: Request, city_id: int | None = None, lang: str = "ru"):
    user = _staff(request)
    db = request.app.state.db
    orders.expire_stale(db)
    cid = _city(user, city_id)
    park_filter = "AND u.park_id = ?" if user["role"] == "park" else ""
    args = [cid] + ([user["park_id"]] if user["role"] == "park" else [])
    stale = orders.iso(orders.now_utc() - timedelta(minutes=orders.DRIVER_STALE_MIN))
    drivers = db.all(
        "SELECT u.id, u.name, u.login, u.bot, p.name park, c.make, c.model, c.plate, c.classes, "
        "ds.online, ds.lat, ds.lng, ds.updated_at, "
        "(SELECT o.id FROM orders o WHERE o.driver_id = u.id AND o.status IN "
        " ('accepted','arrived','in_trip')) AS order_id "
        "FROM users u JOIN parks p ON p.id = u.park_id LEFT JOIN cars c ON c.driver_id = u.id "
        "LEFT JOIN driver_state ds ON ds.driver_id = u.id "
        f"WHERE u.role = 'driver' AND u.active = 1 AND u.city_id = ? {park_filter} "
        "ORDER BY u.name", *args)
    for d in drivers:
        online = bool(d["online"]) and (d["updated_at"] or "") >= stale
        d["state"] = "busy" if d["order_id"] else ("free" if online else "offline")
        d["rating"] = orders.driver_rating(db, d["id"])
    local_midnight = datetime.now(pricing.TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    since = orders.iso(local_midnight)
    rows = db.all("SELECT * FROM orders WHERE city_id = ? AND (status IN "
                  "('searching','accepted','arrived','in_trip') OR created_at >= ?) "
                  "ORDER BY id DESC LIMIT 100", cid, since)
    if user["role"] == "park":
        my = {d["id"] for d in drivers}
        # Парк видит поиск по городу (может взять заказ) и поездки своих водителей.
        rows = [o for o in rows if o["status"] == "searching" or o["driver_id"] in my]
    done = [o for o in rows if o["status"] == "completed"]
    return {
        "city_id": cid,
        "stats": {
            "drivers_free": sum(d["state"] == "free" for d in drivers),
            "drivers_busy": sum(d["state"] == "busy" for d in drivers),
            "searching": sum(o["status"] == "searching" for o in rows),
            "active": sum(o["status"] in orders.ACTIVE for o in rows),
            "completed_today": len(done),
            "revenue_today": sum(o["final_price"] or 0 for o in done),
            "commission_today": sum(o["commission"] or 0 for o in done),
        },
        "drivers": drivers,
        "orders": [orders.order_view(db, o, lang) | {"driver_id": o["driver_id"]} for o in rows],
        "tariffs": [{"code": t["code"], "name": pick(t, "name", lang)} for t in orders.tariffs(db, cid)],
    }


@router.post("/orders")
def api_phone_order(request: Request, body: PhoneOrderIn, lang: str = "ru"):
    user = _staff(request)
    db = request.app.state.db
    phone = normalize_phone(body.phone)
    if not phone:
        fail("bad_phone", "Неверный номер телефона")
    try:
        o = orders.create_order(
            db, city_id=_city(user, body.city_id), tariff=body.tariff, from_addr=body.from_addr,
            from_lat=body.from_lat, from_lng=body.from_lng, to_addr=body.to_addr,
            to_lat=body.to_lat, to_lng=body.to_lng, phone=phone, name=body.name,
            payment=body.payment, comment=body.comment, source="dispatch",
            geo=request.app.state.geo)
    except orders.OrderError as e:
        order_error(e)
    return orders.order_view(db, o, lang)


def _check_scope(db, user: dict, order_id: int) -> dict:
    try:
        o = orders.get_order(db, order_id)
    except orders.OrderError as e:
        order_error(e)
    if user["role"] == "park" and o["city_id"] != user["city_id"]:
        fail("not_found", "Заказ не найден", 404)
    if user["role"] == "park" and o["status"] != "searching" and o["driver_id"]:
        drv = db.one("SELECT park_id FROM users WHERE id = ?", o["driver_id"])
        if not drv or drv["park_id"] != user["park_id"]:
            fail("forbidden", "Заказ выполняет другой парк", 403)
    return o


@router.post("/orders/{order_id}/assign")
def api_assign(request: Request, order_id: int, body: AssignIn, lang: str = "ru"):
    user = _staff(request)
    db = request.app.state.db
    o = _check_scope(db, user, order_id)
    drv = db.one("SELECT * FROM users WHERE id = ? AND role = 'driver' AND active = 1", body.driver_id)
    if not drv or drv["city_id"] != o["city_id"]:
        fail("not_found", "Водитель не найден", 404)
    if user["role"] == "park" and drv["park_id"] != user["park_id"]:
        fail("forbidden", "Можно назначать только водителей своего парка", 403)
    try:
        return orders.order_view(db, orders.dispatch_assign(db, order_id, body.driver_id), lang)
    except orders.OrderError as e:
        order_error(e)


@router.post("/orders/{order_id}/cancel")
def api_dispatch_cancel(request: Request, order_id: int, lang: str = "ru"):
    user = _staff(request)
    db = request.app.state.db
    _check_scope(db, user, order_id)
    try:
        return orders.order_view(db, orders.cancel(db, order_id, "dispatch", user), lang)
    except orders.OrderError as e:
        order_error(e)
