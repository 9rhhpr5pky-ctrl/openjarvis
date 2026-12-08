"""Расчёт цены поездки: фиксированная цена при заказе + платное ожидание.

Пока без маршрутизатора: расстояние по прямой × коэффициент извилистости
дорог, время — по средней скорости в городе. На следующем шаге сюда
подключается маршрут из картографического API (2GIS / OSRM).
"""

from __future__ import annotations

import math
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Almaty")      # с 2024 г. весь Казахстан живёт по UTC+5
ROAD_FACTOR = 1.35                 # дорога длиннее прямой
CITY_SPEED_KMH = 24                # средняя скорость с пробками
NIGHT_HOURS = (23, 6)              # ночной коэффициент с 23:00 до 06:00
NIGHT_FACTOR = 1.2
MAX_SURGE = 2.5


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def route_estimate(from_lat, from_lng, to_lat, to_lng) -> tuple[float, int]:
    """(км по дорогам, минуты в пути). Без точки назначения — 0, 0."""
    if to_lat is None or to_lng is None:
        return 0.0, 0
    km = haversine_km(from_lat, from_lng, to_lat, to_lng) * ROAD_FACTOR
    minutes = max(1, round(km / CITY_SPEED_KMH * 60))
    return round(km, 1), minutes


def eta_minutes(km_straight: float) -> int:
    """Время подачи по прямому расстоянию до клиента."""
    return max(1, round(km_straight * ROAD_FACTOR / CITY_SPEED_KMH * 60))


def is_night(now: datetime | None = None) -> bool:
    h = (now or datetime.now(TZ)).astimezone(TZ).hour
    start, end = NIGHT_HOURS
    return h >= start or h < end


def surge_for(searching: int, free_drivers: int) -> float:
    """Повышающий коэффициент спроса: заказов в поиске больше, чем свободных машин."""
    if searching <= free_drivers or searching < 3:
        return 1.0
    ratio = searching / max(free_drivers, 1)
    return min(MAX_SURGE, round(1 + 0.25 * (ratio - 1), 1))


def round_tenge(x: float) -> int:
    return int(math.ceil(x / 10.0) * 10)


def trip_price(tariff: dict, km: float, minutes: int, surge: float = 1.0,
               night: bool = False) -> int:
    raw = tariff["base"] + tariff["per_km"] * km + tariff["per_min"] * minutes
    raw = max(raw, tariff["min_fare"])
    if night:
        raw *= NIGHT_FACTOR
    return round_tenge(raw * surge)


def wait_fee(tariff: dict, waited_min: float) -> int:
    paid = max(0, math.floor(waited_min) - tariff["free_wait_min"])
    return paid * tariff["wait_per_min"]
