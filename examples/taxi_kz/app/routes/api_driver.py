"""API водителя: выход на линию, координаты, предложения заказов, статусы поездки."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from .. import orders
from ..auth import require_user
from ..i18n import pick
from .common import fail, order_error

router = APIRouter(prefix="/api/driver")


class OnlineIn(BaseModel):
    online: bool


class LocationIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


def _driver(request: Request) -> dict:
    return require_user(request, {"driver"})


@router.get("/state")
def api_state(request: Request, lang: str = "ru"):
    d = _driver(request)
    db = request.app.state.db
    st = db.one("SELECT * FROM driver_state WHERE driver_id = ?", d["id"]) or {}
    car = db.one("SELECT * FROM cars WHERE driver_id = ?", d["id"])
    park = db.one("SELECT name, commission_pct FROM parks WHERE id = ?", d["park_id"])
    active = orders.active_order_for_driver(db, d["id"])
    offers = [] if active else orders.offers_for_driver(db, d)
    tariff_names = {t["code"]: pick(t, "name", lang) for t in orders.tariffs(db, d["city_id"])}
    return {
        "driver": {"name": d["name"], "phone": d["login"], "rating": orders.driver_rating(db, d["id"])},
        "park": park,
        "car": car and {"make": car["make"], "model": car["model"], "plate": car["plate"],
                        "color": pick(car, "color", lang),
                        "classes": [tariff_names.get(c, c) for c in car["classes"].split(",")]},
        "online": bool(st.get("online")), "lat": st.get("lat"), "lng": st.get("lng"),
        "today": orders.driver_today(db, d["id"]),
        "order": orders.order_view(db, active, lang) if active else None,
        "offers": [{
            "id": o["id"], "tariff_name": tariff_names.get(o["tariff"], o["tariff"]),
            "from_addr": o["from_addr"], "to_addr": o["to_addr"], "price": o["price"],
            "distance_km": o["distance_km"], "pickup_km": o["pickup_km"], "eta_min": o["eta_min"],
            "payment": o["payment"], "comment": o["comment"], "surge": o["surge"],
            "from_lat": o["from_lat"], "from_lng": o["from_lng"],
        } for o in offers],
    }


@router.post("/online")
def api_online(request: Request, body: OnlineIn):
    d = _driver(request)
    db = request.app.state.db
    if not body.online and orders.active_order_for_driver(db, d["id"]):
        fail("has_active", "Сначала завершите текущий заказ", 409)
    return orders.set_driver_state(db, d["id"], online=body.online)


@router.post("/location")
def api_location(request: Request, body: LocationIn):
    d = _driver(request)
    return orders.set_driver_state(request.app.state.db, d["id"], lat=body.lat, lng=body.lng)


ACTIONS = {
    "accept": orders.accept,
    "arrived": orders.driver_arrived,
    "start": orders.driver_start,
    "finish": orders.driver_finish,
    "cancel": lambda db, d, oid: orders.cancel(db, oid, "driver", d),
}


@router.post("/orders/{order_id}/{action}")
def api_action(request: Request, order_id: int, action: str, lang: str = "ru"):
    d = _driver(request)
    db = request.app.state.db
    if action not in ACTIONS:
        order_error(orders.OrderError("not_found", "Неизвестное действие"))
    try:
        o = ACTIONS[action](db, d, order_id)
    except orders.OrderError as e:
        order_error(e)
    return orders.order_view(db, o, lang)
