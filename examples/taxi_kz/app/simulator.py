"""Демо-водители (users.bot = 1): сами выходят на линию, принимают заказы и везут.

Нужны, чтобы показать пассажирское приложение без второго телефона.
Время ускорено: машина проезжает ~150 м за тик (3 с). Включается
переменной ``DEMO_BOTS=1``; в продакшне выключить.
"""

from __future__ import annotations

import asyncio
import logging
import math
import random

from . import orders, pricing

log = logging.getLogger("taxi.simulator")
TICK_SEC = 3
STEP_KM = 0.15
ACCEPT_AFTER_SEC = 5
WAIT_TICKS = 2

_wait: dict[int, int] = {}
_path_i: dict[int, int] = {}      # заказ → индекс следующей точки маршрута


def _step_towards(lat, lng, tlat, tlng, km):
    d = pricing.haversine_km(lat, lng, tlat, tlng)
    if d <= km:
        return tlat, tlng, True
    f = km / d
    return lat + (tlat - lat) * f, lng + (tlng - lng) * f, False


def advance_along(lat, lng, path, idx, km):
    """Проехать ``km`` вдоль линии маршрута от текущей точки. → (lat, lng, idx, доехали)."""
    while idx < len(path):
        tlat, tlng = path[idx]
        d = pricing.haversine_km(lat, lng, tlat, tlng)
        if d > km:
            lat, lng, _ = _step_towards(lat, lng, tlat, tlng, km)
            return lat, lng, idx, False
        lat, lng, km, idx = tlat, tlng, km - d, idx + 1
    return lat, lng, idx, True


def _wander(lat, lng, city):
    lat += random.uniform(-0.0015, 0.0015)
    lng += random.uniform(-0.0015, 0.0015)
    # держимся в ~5 км от центра города
    if pricing.haversine_km(lat, lng, city["lat"], city["lng"]) > 5:
        lat, lng, _ = _step_towards(lat, lng, city["lat"], city["lng"], 0.5)
    return lat, lng


def tick(db) -> None:
    orders.expire_stale(db)
    bots = db.all("SELECT u.*, ds.lat, ds.lng FROM users u JOIN driver_state ds "
                  "ON ds.driver_id = u.id WHERE u.bot = 1 AND u.active = 1")
    for b in bots:
        try:
            _tick_driver(db, b)
        except orders.OrderError:
            pass  # заказ успел забрать другой водитель — не страшно


def _tick_driver(db, b: dict) -> None:
    city = db.one("SELECT * FROM cities WHERE id = ?", b["city_id"])
    lat, lng = b["lat"] or city["lat"], b["lng"] or city["lng"]
    o = orders.active_order_for_driver(db, b["id"])
    if not o:
        offers = orders.offers_for_driver(db, b)
        for off in offers:
            age = (orders.now_utc() - orders.parse(off["created_at"])).total_seconds()
            if age >= ACCEPT_AFTER_SEC + random.random() * 4:
                orders.accept(db, b, off["id"])
                return
        lat, lng = _wander(lat, lng, city)
        orders.set_driver_state(db, b["id"], online=True, lat=lat, lng=lng)
        return
    if o["status"] == "accepted":
        lat, lng, done = _step_towards(lat, lng, o["from_lat"], o["from_lng"], STEP_KM)
        orders.set_driver_state(db, b["id"], lat=lat, lng=lng)
        if done:
            orders.driver_arrived(db, b, o["id"])
            _wait[o["id"]] = WAIT_TICKS
    elif o["status"] == "arrived":
        _wait[o["id"]] = _wait.get(o["id"], WAIT_TICKS) - 1
        orders.set_driver_state(db, b["id"], lat=lat, lng=lng)
        if _wait[o["id"]] <= 0:
            _wait.pop(o["id"], None)
            orders.driver_start(db, b, o["id"])
    elif o["status"] == "in_trip":
        tlat, tlng = o["to_lat"], o["to_lng"]
        if tlat is None:  # без адреса назначения — везём ~2 км в сторону центра
            tlat, tlng = city["lat"] + 0.01 * math.cos(o["id"]), city["lng"] + 0.01 * math.sin(o["id"])
        path = orders.route_path(o) or [[tlat, tlng]]
        lat, lng, idx, done = advance_along(lat, lng, path, _path_i.get(o["id"], 0), STEP_KM * 2)
        _path_i[o["id"]] = idx
        orders.set_driver_state(db, b["id"], lat=lat, lng=lng)
        if done:
            _path_i.pop(o["id"], None)
            orders.driver_finish(db, b, o["id"])


async def run(db) -> None:
    while True:
        try:
            tick(db)
        except Exception:  # симулятор не должен ронять сервер
            log.exception("simulator tick failed")
        await asyncio.sleep(TICK_SEC)
