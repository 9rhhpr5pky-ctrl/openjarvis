"""Жизненный цикл заказа и подбор водителя.

searching → accepted → arrived → in_trip → completed
     └──────────┴──────────┴─────→ cancelled

* Заказ видят свободные водители на линии, у которых машина подходит по
  тарифу, в радиусе подачи. Радиус растёт, пока заказ ищет машину.
* Принять заказ может только один водитель: атомарный UPDATE по статусу
  ``searching`` + уникальный индекс «один активный заказ на водителя».
* Цена фиксируется при заказе; сверху — только платное ожидание.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from . import geo as geomod
from . import pricing
from .i18n import pick

ACTIVE = ("accepted", "arrived", "in_trip")
OPEN = ("searching",) + ACTIVE
SEARCH_TIMEOUT_MIN = 10           # без машины дольше — заказ отменяется системой
DRIVER_STALE_MIN = 5              # водитель без обновления координат — не на линии
RADIUS_START_KM, RADIUS_STEP_KM, RADIUS_MAX_KM = 3.0, 1.0, 10.0   # +1 км каждые 30 с
PAYMENTS = ("cash", "card", "kaspi")


class OrderError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse(ts: str | None) -> datetime | None:
    return datetime.fromisoformat(ts) if ts else None


# --- Справочники ------------------------------------------------------------

def get_city(db, city_id: int) -> dict:
    c = db.one("SELECT * FROM cities WHERE id = ? AND active = 1", city_id)
    if not c:
        raise OrderError("not_found", "Город не найден")
    return c


def tariffs(db, city_id: int) -> list[dict]:
    return db.all("SELECT * FROM tariffs WHERE city_id = ? AND active = 1 ORDER BY sort, id", city_id)


def get_tariff(db, city_id: int, code: str) -> dict:
    t = db.one("SELECT * FROM tariffs WHERE city_id = ? AND code = ? AND active = 1", city_id, code)
    if not t:
        raise OrderError("bad_tariff", "Тариф недоступен в этом городе")
    return t


# --- Водители на линии ------------------------------------------------------

def _free_drivers_sql(extra: str = "") -> str:
    return (
        "SELECT u.id, u.name, u.park_id, ds.lat, ds.lng, c.id AS car_id, c.classes "
        "FROM driver_state ds JOIN users u ON u.id = ds.driver_id "
        "JOIN cars c ON c.driver_id = u.id JOIN parks p ON p.id = u.park_id "
        "WHERE ds.online = 1 AND u.active = 1 AND p.active = 1 AND ds.updated_at >= ? "
        "AND u.city_id = ? AND ds.lat IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.driver_id = u.id "
        "                AND o.status IN ('accepted','arrived','in_trip')) " + extra)


def free_drivers(db, city_id: int, tariff: str | None = None) -> list[dict]:
    since = iso(now_utc() - timedelta(minutes=DRIVER_STALE_MIN))
    rows = db.all(_free_drivers_sql(), since, city_id)
    if tariff:
        rows = [r for r in rows if tariff in r["classes"].split(",")]
    return rows


def city_load(db, city_id: int) -> tuple[int, int]:
    searching = db.one("SELECT COUNT(*) n FROM orders WHERE city_id = ? AND status = 'searching'",
                       city_id)["n"]
    return searching, len(free_drivers(db, city_id))


def expire_stale(db) -> int:
    """Отменить заказы, которые слишком долго ищут машину."""
    cutoff = iso(now_utc() - timedelta(minutes=SEARCH_TIMEOUT_MIN))
    return db.changes("UPDATE orders SET status = 'cancelled', cancelled_by = 'system', "
                      "finished_at = ? WHERE status = 'searching' AND created_at < ?",
                      iso(now_utc()), cutoff)


# --- Расчёт цены ------------------------------------------------------------

def _route(geo, from_lat, from_lng, to_lat, to_lng) -> geomod.Route:
    if geo is None:
        return geomod.estimate_route(from_lat, from_lng, to_lat, to_lng)
    return geo.route(from_lat, from_lng, to_lat, to_lng)


def quote(db, city_id: int, from_lat: float, from_lng: float,
          to_lat: float | None, to_lng: float | None, lang: str = "ru", geo=None) -> dict:
    get_city(db, city_id)
    route = _route(geo, from_lat, from_lng, to_lat, to_lng)
    km, minutes = route.km, route.minutes
    searching, free = city_load(db, city_id)
    surge = pricing.surge_for(searching, free)
    night = pricing.is_night()
    items = []
    for t in tariffs(db, city_id):
        drivers = free_drivers(db, city_id, t["code"])
        dists = [pricing.haversine_km(from_lat, from_lng, d["lat"], d["lng"]) for d in drivers]
        near = min(dists) if dists else None
        items.append({
            "code": t["code"], "name": pick(t, "name", lang), "seats": t["seats"],
            "price": pricing.trip_price(t, km, minutes, surge, night),
            "eta_min": pricing.eta_minutes(near) if near is not None and near <= RADIUS_MAX_KM else None,
            "free_wait_min": t["free_wait_min"], "wait_per_min": t["wait_per_min"],
        })
    return {"distance_km": km, "duration_min": minutes, "surge": surge, "night": night,
            "route": {"path": route.path, "source": route.source}, "tariffs": items}


# --- Создание заказа --------------------------------------------------------

def create_order(db, *, city_id: int, tariff: str, from_addr: str, from_lat: float,
                 from_lng: float, to_addr: str = "", to_lat: float | None = None,
                 to_lng: float | None = None, phone: str, name: str = "",
                 passenger_id: int | None = None, payment: str = "cash", comment: str = "",
                 source: str = "app", geo=None) -> dict:
    if payment not in PAYMENTS:
        raise OrderError("bad_payment", "Неизвестный способ оплаты")
    get_city(db, city_id)
    t = get_tariff(db, city_id, tariff)
    # Маршрут строится на сервере: цене от клиента мы не доверяем.
    route = _route(geo, from_lat, from_lng, to_lat, to_lng)
    km, minutes = route.km, route.minutes
    searching, free = city_load(db, city_id)
    surge = pricing.surge_for(searching, free)
    price = pricing.trip_price(t, km, minutes, surge, pricing.is_night())
    try:
        oid = db.run(
            "INSERT INTO orders(city_id, passenger_id, phone, name, tariff, from_addr, from_lat, "
            "from_lng, to_addr, to_lat, to_lng, distance_km, duration_min, route_path, route_source, "
            "surge, price, payment, comment, source, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            city_id, passenger_id, phone, name.strip()[:60], tariff, from_addr.strip()[:200],
            from_lat, from_lng, to_addr.strip()[:200], to_lat, to_lng, km, minutes,
            geomod.path_json(route) if route.path else None, route.source, surge, price,
            payment, comment.strip()[:300], source, iso(now_utc()))
    except sqlite3.IntegrityError:
        raise OrderError("has_active", "У вас уже есть активный заказ")
    return get_order(db, oid)


def get_order(db, order_id: int) -> dict:
    o = db.one("SELECT * FROM orders WHERE id = ?", order_id)
    if not o:
        raise OrderError("not_found", "Заказ не найден")
    return o


def active_order_for_passenger(db, passenger_id: int) -> dict | None:
    return db.one("SELECT * FROM orders WHERE passenger_id = ? AND status IN "
                  "('searching','accepted','arrived','in_trip')", passenger_id)


def active_order_for_driver(db, driver_id: int) -> dict | None:
    return db.one("SELECT * FROM orders WHERE driver_id = ? AND status IN "
                  "('accepted','arrived','in_trip')", driver_id)


# --- Водитель ---------------------------------------------------------------

def set_driver_state(db, driver_id: int, online: bool | None = None,
                     lat: float | None = None, lng: float | None = None) -> dict:
    db.run("INSERT INTO driver_state(driver_id, online, updated_at) VALUES (?, 0, ?) "
           "ON CONFLICT(driver_id) DO NOTHING", driver_id, iso(now_utc()))
    if online is not None:
        db.run("UPDATE driver_state SET online = ?, updated_at = ? WHERE driver_id = ?",
               int(online), iso(now_utc()), driver_id)
    if lat is not None and lng is not None:
        db.run("UPDATE driver_state SET lat = ?, lng = ?, updated_at = ? WHERE driver_id = ?",
               lat, lng, iso(now_utc()), driver_id)
    return db.one("SELECT * FROM driver_state WHERE driver_id = ?", driver_id)


def search_radius(order: dict, now: datetime | None = None) -> float:
    age = ((now or now_utc()) - parse(order["created_at"])).total_seconds()
    return min(RADIUS_MAX_KM, RADIUS_START_KM + RADIUS_STEP_KM * max(0, age) // 30)


def offers_for_driver(db, driver: dict) -> list[dict]:
    """Заказы в поиске, которые этот водитель может взять, ближние первыми."""
    expire_stale(db)
    st = db.one("SELECT * FROM driver_state WHERE driver_id = ?", driver["id"])
    car = db.one("SELECT * FROM cars WHERE driver_id = ?", driver["id"])
    if not st or not st["online"] or st["lat"] is None or not car:
        return []
    if active_order_for_driver(db, driver["id"]):
        return []
    classes = car["classes"].split(",")
    result = []
    for o in db.all("SELECT * FROM orders WHERE city_id = ? AND status = 'searching' "
                    "ORDER BY id", driver["city_id"]):
        if o["tariff"] not in classes:
            continue
        dist = pricing.haversine_km(st["lat"], st["lng"], o["from_lat"], o["from_lng"])
        if dist <= search_radius(o):
            result.append(o | {"pickup_km": round(dist, 1), "eta_min": pricing.eta_minutes(dist)})
    return sorted(result, key=lambda x: x["pickup_km"])


def _assign(db, order_id: int, driver_id: int) -> dict:
    car = db.one("SELECT * FROM cars WHERE driver_id = ?", driver_id)
    if not car:
        raise OrderError("no_car", "У водителя нет машины")
    o = get_order(db, order_id)
    if o["tariff"] not in car["classes"].split(","):
        raise OrderError("bad_class", "Машина не подходит под тариф")
    try:
        n = db.changes("UPDATE orders SET status = 'accepted', driver_id = ?, car_id = ?, "
                       "accepted_at = ? WHERE id = ? AND status = 'searching'",
                       driver_id, car["id"], iso(now_utc()), order_id)
    except sqlite3.IntegrityError:
        raise OrderError("driver_busy", "У водителя уже есть заказ")
    if not n:
        raise OrderError("taken", "Заказ уже принят другим водителем или отменён")
    return get_order(db, order_id)


def accept(db, driver: dict, order_id: int) -> dict:
    if not any(o["id"] == order_id for o in offers_for_driver(db, driver)):
        o = db.one("SELECT status FROM orders WHERE id = ?", order_id)
        if o and o["status"] != "searching":
            raise OrderError("taken", "Заказ уже принят другим водителем или отменён")
        raise OrderError("not_available", "Заказ вам недоступен")
    return _assign(db, order_id, driver["id"])


def dispatch_assign(db, order_id: int, driver_id: int) -> dict:
    """Диспетчер назначает конкретного водителя (заказ по телефону и т.п.)."""
    st = db.one("SELECT * FROM driver_state WHERE driver_id = ?", driver_id)
    if not st or not st["online"]:
        raise OrderError("driver_offline", "Водитель не на линии")
    return _assign(db, order_id, driver_id)


def _driver_order(db, driver: dict, order_id: int) -> dict:
    o = get_order(db, order_id)
    if o["driver_id"] != driver["id"]:
        raise OrderError("not_found", "Заказ не найден")
    return o


def _move(db, order_id: int, frm: str, to: str, **fields) -> dict:
    sets = ", ".join(["status = ?"] + [f"{k} = ?" for k in fields])
    n = db.changes(f"UPDATE orders SET {sets} WHERE id = ? AND status = ?",
                   to, *fields.values(), order_id, frm)
    if not n:
        raise OrderError("bad_state", "Действие недоступно для текущего статуса заказа")
    return get_order(db, order_id)


def driver_arrived(db, driver: dict, order_id: int) -> dict:
    _driver_order(db, driver, order_id)
    return _move(db, order_id, "accepted", "arrived", arrived_at=iso(now_utc()))


def driver_start(db, driver: dict, order_id: int) -> dict:
    o = _driver_order(db, driver, order_id)
    now = now_utc()
    fee = 0
    if o["arrived_at"]:
        t = get_tariff(db, o["city_id"], o["tariff"])
        fee = pricing.wait_fee(t, (now - parse(o["arrived_at"])).total_seconds() / 60)
    return _move(db, order_id, "arrived", "in_trip", started_at=iso(now), wait_fee=fee)


def driver_finish(db, driver: dict, order_id: int) -> dict:
    o = _driver_order(db, driver, order_id)
    final = o["price"] + o["wait_fee"]
    park = db.one("SELECT p.* FROM parks p JOIN users u ON u.park_id = p.id WHERE u.id = ?",
                  driver["id"])
    commission = round(final * (park["commission_pct"] if park else 0) / 100)
    return _move(db, order_id, "in_trip", "completed", finished_at=iso(now_utc()),
                 final_price=final, commission=commission)


def cancel(db, order_id: int, by: str, actor: dict | None = None) -> dict:
    o = get_order(db, order_id)
    if by == "passenger" and (not actor or o["passenger_id"] != actor["id"]):
        raise OrderError("not_found", "Заказ не найден")
    if by == "driver" and (not actor or o["driver_id"] != actor["id"]):
        raise OrderError("not_found", "Заказ не найден")
    allowed = {"passenger": ("searching", "accepted", "arrived"),
               "driver": ("accepted", "arrived"),
               "dispatch": OPEN}[by]
    if o["status"] not in allowed:
        raise OrderError("bad_state", "Этот заказ уже нельзя отменить")
    if by == "driver":
        # Водитель отказался — заказ возвращается в поиск, пассажир не теряет его.
        n = db.changes("UPDATE orders SET status = 'searching', driver_id = NULL, car_id = NULL, "
                       "accepted_at = NULL, arrived_at = NULL, created_at = ? "
                       "WHERE id = ? AND status = ?", iso(now_utc()), order_id, o["status"])
    else:
        n = db.changes("UPDATE orders SET status = 'cancelled', cancelled_by = ?, finished_at = ? "
                       "WHERE id = ? AND status = ?", by, iso(now_utc()), order_id, o["status"])
    if not n:
        raise OrderError("bad_state", "Статус заказа изменился, обновите страницу")
    return get_order(db, order_id)


def rate(db, passenger: dict, order_id: int, stars: int, comment: str = "") -> dict:
    o = get_order(db, order_id)
    if o["passenger_id"] != passenger["id"]:
        raise OrderError("not_found", "Заказ не найден")
    if o["status"] != "completed":
        raise OrderError("bad_state", "Оценить можно только завершённую поездку")
    if o["rating"]:
        raise OrderError("already_rated", "Поездка уже оценена")
    if not 1 <= stars <= 5:
        raise OrderError("bad_rating", "Оценка от 1 до 5")
    db.run("UPDATE orders SET rating = ?, rating_comment = ? WHERE id = ?",
           stars, comment.strip()[:300], order_id)
    return get_order(db, order_id)


def driver_rating(db, driver_id: int) -> float | None:
    r = db.one("SELECT AVG(rating) a, COUNT(rating) n FROM (SELECT rating FROM orders "
               "WHERE driver_id = ? AND rating IS NOT NULL ORDER BY id DESC LIMIT 100)", driver_id)
    return round(r["a"], 2) if r and r["n"] else None


def driver_today(db, driver_id: int) -> dict:
    local_midnight = datetime.now(pricing.TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    r = db.one("SELECT COUNT(*) n, COALESCE(SUM(final_price),0) gross, "
               "COALESCE(SUM(commission),0) fee FROM orders WHERE driver_id = ? "
               "AND status = 'completed' AND finished_at >= ?", driver_id, iso(local_midnight))
    return {"trips": r["n"], "gross": r["gross"], "commission": r["fee"],
            "net": r["gross"] - r["fee"]}


# --- Представление для клиента ---------------------------------------------

def route_path(o: dict) -> list[list[float]]:
    try:
        return json.loads(o.get("route_path") or "[]")
    except ValueError:
        return []


def order_view(db, o: dict, lang: str = "ru") -> dict:
    view = {k: o[k] for k in (
        "id", "status", "tariff", "from_addr", "from_lat", "from_lng", "to_addr", "to_lat",
        "to_lng", "distance_km", "duration_min", "surge", "price", "wait_fee", "final_price",
        "payment", "comment", "created_at", "accepted_at", "arrived_at", "started_at",
        "finished_at", "rating", "cancelled_by", "phone", "name", "source", "route_source")}
    view["route_path"] = route_path(o)
    t = db.one("SELECT * FROM tariffs WHERE city_id = ? AND code = ?", o["city_id"], o["tariff"])
    view["tariff_name"] = pick(t, "name", lang) if t else o["tariff"]
    view["free_wait_min"] = t["free_wait_min"] if t else 0
    view["driver"] = None
    if o["driver_id"]:
        d = db.one("SELECT u.name, u.login, p.name park FROM users u "
                   "LEFT JOIN parks p ON p.id = u.park_id WHERE u.id = ?", o["driver_id"])
        car = db.one("SELECT * FROM cars WHERE id = ?", o["car_id"]) if o["car_id"] else None
        st = db.one("SELECT lat, lng FROM driver_state WHERE driver_id = ?", o["driver_id"])
        view["driver"] = {
            "name": d["name"], "phone": d["login"], "park": d["park"],
            "rating": driver_rating(db, o["driver_id"]),
            "car": {"make": car["make"], "model": car["model"], "plate": car["plate"],
                    "color": pick(car, "color", lang)} if car else None,
            "lat": st["lat"] if st else None, "lng": st["lng"] if st else None,
        }
        if o["status"] == "accepted" and st and st["lat"] is not None:
            km = pricing.haversine_km(st["lat"], st["lng"], o["from_lat"], o["from_lng"])
            view["eta_min"] = pricing.eta_minutes(km)
    return view
