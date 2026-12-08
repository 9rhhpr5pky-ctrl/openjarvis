"""Геосервисы: поиск адресов, адрес по точке, маршрут по дорогам.

Два провайдера с одним интерфейсом:

* ``TwoGisProvider`` — API 2GIS (нужен ключ ``DGIS_API_KEY``):
  подсказки адресов и мест, обратное геокодирование, маршрут с учётом пробок.
  Ключ живёт только на сервере: браузер ходит в наш API, не в 2GIS.
* ``LocalProvider`` — без внешних сервисов: популярные места из базы и
  расстояние по прямой × коэффициент. Используется, когда ключа нет, и как
  запасной вариант, если 2GIS не ответил: заказ такси не должен ломаться
  из-за недоступной карты.

Ответы кешируются в памяти процесса, чтобы не тратить платную квоту на
одинаковые запросы (пассажир двигает точку, страница опрашивает цену).
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field

import httpx

from . import pricing
from .i18n import pick

log = logging.getLogger("taxi.geo")

MAX_PATH_POINTS = 400


@dataclass
class Route:
    km: float
    minutes: int
    path: list[list[float]] = field(default_factory=list)   # [[lat, lng], ...]
    source: str = "estimate"                                 # 2gis | estimate


@dataclass
class Place:
    name: str
    address: str
    lat: float
    lng: float

    def as_dict(self) -> dict:
        return {"name": self.name, "address": self.address, "lat": self.lat, "lng": self.lng}


class TTLCache:
    def __init__(self, ttl: float, size: int = 5000):
        self.ttl, self.size = ttl, size
        self.data: dict = {}
        self.lock = threading.Lock()

    def get(self, key):
        with self.lock:
            hit = self.data.get(key)
            if hit and hit[0] > time.monotonic():
                return hit[1]
            self.data.pop(key, None)
            return None

    def put(self, key, value):
        with self.lock:
            if len(self.data) >= self.size:          # простая защита от разрастания
                self.data.pop(next(iter(self.data)))
            self.data[key] = (time.monotonic() + self.ttl, value)


def thin(path: list[list[float]], limit: int = MAX_PATH_POINTS) -> list[list[float]]:
    """Сократить число точек линии маршрута, сохранив начало и конец."""
    if len(path) <= limit:
        return path
    step = (len(path) - 1) / (limit - 1)
    return [path[round(i * step)] for i in range(limit)]


def estimate_route(from_lat, from_lng, to_lat, to_lng) -> Route:
    km, minutes = pricing.route_estimate(from_lat, from_lng, to_lat, to_lng)
    path = [[from_lat, from_lng], [to_lat, to_lng]] if to_lat is not None else []
    return Route(km, minutes, path, "estimate")


# --- Без внешних сервисов -------------------------------------------------

class LocalProvider:
    name = "local"

    def __init__(self, db):
        self.db = db

    def suggest(self, city: dict, q: str, lang: str = "ru") -> list[Place]:
        q = q.strip().lower()
        rows = self.db.all("SELECT * FROM places WHERE city_id = ? ORDER BY id", city["id"])
        out = [Place(pick(p, "name", lang), pick(city, "name", lang), p["lat"], p["lng"]) for p in rows]
        return [p for p in out if q in p.name.lower()][:10]

    def reverse(self, lat: float, lng: float, lang: str = "ru") -> str | None:
        return None

    def route(self, from_lat, from_lng, to_lat, to_lng) -> Route:
        return estimate_route(from_lat, from_lng, to_lat, to_lng)


# --- 2GIS -----------------------------------------------------------------

_WKT_POINT = re.compile(r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")


def parse_wkt_line(wkt: str) -> list[list[float]]:
    """``LINESTRING(lon lat, lon lat)`` → ``[[lat, lon], ...]``."""
    if not wkt or "(" not in wkt:
        return []
    body = wkt[wkt.index("(") + 1: wkt.rindex(")")]
    return [[float(lat), float(lon)] for lon, lat in _WKT_POINT.findall(body)]


class GeoError(Exception):
    pass


class TwoGisProvider:
    name = "2gis"
    CATALOG = "https://catalog.api.2gis.com/3.0"
    ROUTING = "https://routing.api.2gis.com/routing/7.0.0/global"
    LOCALES = {"ru": "ru_KZ", "kk": "kk_KZ"}

    def __init__(self, key: str, fallback: LocalProvider, client: httpx.Client | None = None,
                 transport: str | None = None, timeout: float = 4.0):
        self.key = key
        self.fallback = fallback
        self.client = client or httpx.Client(timeout=timeout)
        self.transport = transport or os.environ.get("DGIS_TRANSPORT", "driving")
        self.route_cache = TTLCache(ttl=300)          # 5 мин: пробки меняются
        self.suggest_cache = TTLCache(ttl=3600)
        self.reverse_cache = TTLCache(ttl=86400)
        self.calls = 0                                # для тестов и мониторинга

    # -- HTTP --
    def _get(self, path: str, params: dict) -> dict:
        self.calls += 1
        r = self.client.get(f"{self.CATALOG}{path}", params=params | {"key": self.key})
        data = r.json() if r.content else {}
        code = (data.get("meta") or {}).get("code", r.status_code)
        if code == 404:                              # «ничего не найдено» — это не ошибка
            return {"result": {"items": []}}
        if r.status_code >= 400 or code >= 400:
            err = (data.get("meta") or {}).get("error") or {}
            raise GeoError(f"2GIS {code}: {err.get('message') or r.text[:200]}")
        return data

    def _catalog(self, path: str, params: dict, lang: str) -> list[dict]:
        try:
            data = self._get(path, params | {"locale": self.LOCALES.get(lang, "ru_KZ")})
        except GeoError:
            # Если ключ не принимает казахскую локаль — повторяем без неё.
            data = self._get(path, params)
        return (data.get("result") or {}).get("items") or []

    # -- Подсказки --
    def suggest(self, city: dict, q: str, lang: str = "ru") -> list[Place]:
        q = q.strip()
        key = (city["id"], q.lower(), lang)
        cached = self.suggest_cache.get(key)
        if cached is not None:
            return cached
        try:
            items = self._catalog("/suggests", {
                "q": q, "location": f"{city['lng']},{city['lat']}",
                "fields": "items.point,items.address_name,items.full_name",
            }, lang)
        except (httpx.HTTPError, GeoError, ValueError) as e:
            log.warning("2GIS suggest failed: %s", e)
            return self.fallback.suggest(city, q, lang)
        out = []
        for it in items:
            pt = it.get("point") or {}
            if "lat" not in pt or "lon" not in pt:   # рубрики и запросы без точки пропускаем
                continue
            name = it.get("name") or it.get("full_name") or ""
            address = it.get("address_name") or it.get("full_name") or ""
            if address == name:
                address = ""
            # отбрасываем объекты из других городов (дальше 60 км от центра)
            if pricing.haversine_km(city["lat"], city["lng"], pt["lat"], pt["lon"]) > 60:
                continue
            out.append(Place(name, address, float(pt["lat"]), float(pt["lon"])))
        out = out[:10]
        self.suggest_cache.put(key, out)
        return out

    # -- Адрес по точке --
    def reverse(self, lat: float, lng: float, lang: str = "ru") -> str | None:
        key = (round(lat, 4), round(lng, 4), lang)    # ~10 м
        cached = self.reverse_cache.get(key)
        if cached is not None:
            return cached or None
        try:
            items = self._catalog("/items/geocode", {
                "lat": lat, "lon": lng, "fields": "items.point,items.address_name,items.full_name",
            }, lang)
        except (httpx.HTTPError, GeoError, ValueError) as e:
            log.warning("2GIS reverse failed: %s", e)
            return None
        addr = ""
        if items:
            it = items[0]
            addr = it.get("address_name") or it.get("name") or it.get("full_name") or ""
        self.reverse_cache.put(key, addr)
        return addr or None

    # -- Маршрут --
    def route(self, from_lat, from_lng, to_lat, to_lng) -> Route:
        if to_lat is None or to_lng is None:
            return estimate_route(from_lat, from_lng, None, None)
        key = tuple(round(x, 5) for x in (from_lat, from_lng, to_lat, to_lng))
        cached = self.route_cache.get(key)
        if cached is not None:
            return cached
        try:
            route = self._route(from_lat, from_lng, to_lat, to_lng)
        except (httpx.HTTPError, GeoError, ValueError, KeyError, TypeError) as e:
            log.warning("2GIS routing failed, using estimate: %s", e)
            return estimate_route(from_lat, from_lng, to_lat, to_lng)
        self.route_cache.put(key, route)
        return route

    def _route(self, from_lat, from_lng, to_lat, to_lng) -> Route:
        self.calls += 1
        r = self.client.post(self.ROUTING, params={"key": self.key}, json={
            "points": [{"type": "stop", "lon": from_lng, "lat": from_lat},
                       {"type": "stop", "lon": to_lng, "lat": to_lat}],
            "transport": self.transport,
            "route_mode": "fastest",
            "traffic_mode": "jam",
            "output": "detailed",
        })
        if r.status_code >= 400:
            raise GeoError(f"2GIS routing HTTP {r.status_code}: {r.text[:200]}")
        data = r.json()
        results = data.get("result") or []
        if not results:
            raise GeoError(f"2GIS routing: no route ({data.get('status') or data.get('message')})")
        best = results[0]
        meters, seconds = float(best["total_distance"]), float(best["total_duration"])
        path: list[list[float]] = []
        for m in best.get("maneuvers") or []:
            for g in ((m.get("outcoming_path") or {}).get("geometry") or []):
                for pt in parse_wkt_line(g.get("selection", "")):
                    if not path or path[-1] != pt:
                        path.append(pt)
        if len(path) < 2:
            path = [[from_lat, from_lng], [to_lat, to_lng]]
        return Route(round(meters / 1000, 1), max(1, round(seconds / 60)), thin(path), "2gis")


def make_provider(db) -> LocalProvider | TwoGisProvider:
    local = LocalProvider(db)
    key = os.environ.get("DGIS_API_KEY", "").strip()
    return TwoGisProvider(key, local) if key else local


def path_json(route: Route) -> str:
    return json.dumps([[round(a, 6), round(b, 6)] for a, b in route.path])
