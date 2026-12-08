"""Интеграция с 2GIS: сеть подменена фейковыми ответами (httpx.MockTransport)."""

import json
import sqlite3

import httpx
import pytest

from app import db as dbmod
from app import geo, orders, simulator
from app.geo import LocalProvider, TwoGisProvider, parse_wkt_line
from tests.test_taxi import ALMATY, AIRPORT, app, city_id, db, order_body, passenger  # noqa: F401

ROUTE_OK = {
    "status": "OK",
    "result": [{
        "total_distance": 18400, "total_duration": 1680,
        "maneuvers": [
            {"outcoming_path": {"geometry": [
                {"selection": f"LINESTRING({ALMATY[1]} {ALMATY[0]}, 76.95 43.26)"}]}},
            {"outcoming_path": {"geometry": [
                {"selection": "LINESTRING(76.95 43.26, 77.0 43.31)"},
                {"selection": f"LINESTRING(77.0 43.31, {AIRPORT[1]} {AIRPORT[0]})"}]}},
            {"comment": "финиш"},
        ],
    }],
}
SUGGEST_OK = {"meta": {"code": 200}, "result": {"items": [
    {"name": "Абая проспект, 10", "full_name": "Алматы, Абая проспект, 10", "type": "building",
     "address_name": "Абая проспект, 10", "point": {"lat": 43.2405, "lon": 76.9300}},
    {"name": "Кафе", "type": "rubric"},                                    # без точки
    {"name": "Абай, Астана", "point": {"lat": 51.13, "lon": 71.43}},        # другой город
]}}
GEOCODE_OK = {"meta": {"code": 200}, "result": {"items": [
    {"name": "Дом", "full_name": "Алматы, Панфилова, 98", "address_name": "Панфилова, 98",
     "point": {"lat": 43.2389, "lon": 76.9450}}]}}


class Fake2Gis:
    def __init__(self, route=ROUTE_OK, route_status=200, fail=False):
        self.route, self.route_status, self.fail = route, route_status, fail
        self.requests: list[httpx.Request] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if self.fail:
            raise httpx.ConnectTimeout("timeout", request=req)
        assert req.url.params["key"] == "test-key"
        if req.url.host == "routing.api.2gis.com":
            return httpx.Response(self.route_status, json=self.route)
        if req.url.path.endswith("/suggests"):
            return httpx.Response(200, json=SUGGEST_OK)
        if req.url.path.endswith("/items/geocode"):
            return httpx.Response(200, json=GEOCODE_OK)
        return httpx.Response(404, json={"meta": {"code": 404}})


def use_2gis(app, fake):
    p = TwoGisProvider("test-key", LocalProvider(app.state.db),
                       client=httpx.Client(transport=httpx.MockTransport(fake)))
    app.state.geo = p
    return p


def test_wkt_parse():
    assert parse_wkt_line("LINESTRING(76.9 43.2, 77.01 43.25)") == [[43.2, 76.9], [43.25, 77.01]]
    assert parse_wkt_line("") == []


def test_route_from_2gis(app):
    fake = Fake2Gis()
    p = use_2gis(app, fake)
    r = p.route(*ALMATY, *AIRPORT)
    assert (r.km, r.minutes, r.source) == (18.4, 28, "2gis")
    assert r.path[0] == list(ALMATY) and r.path[-1] == list(AIRPORT)
    assert len(r.path) == 4                             # стыки отрезков не дублируются
    body = json.loads(fake.requests[0].content)
    assert body["points"][0] == {"type": "stop", "lon": ALMATY[1], "lat": ALMATY[0]}
    assert body["traffic_mode"] == "jam"
    p.route(*ALMATY, *AIRPORT)                          # из кеша
    assert len(fake.requests) == 1


@pytest.mark.parametrize("fake", [Fake2Gis(fail=True), Fake2Gis(route_status=500),
                                  Fake2Gis(route={"status": "FAIL", "result": []}),
                                  Fake2Gis(route={"result": [{"weird": 1}]})])
def test_route_falls_back_to_estimate(app, fake):
    r = use_2gis(app, fake).route(*ALMATY, *AIRPORT)
    assert r.source == "estimate" and r.km > 0 and len(r.path) == 2


def test_order_priced_by_road_route(app, db):
    use_2gis(app, Fake2Gis())
    c = passenger(app)
    q = c.post("/api/quote", json={"city_id": city_id(db), "from_lat": ALMATY[0], "from_lng": ALMATY[1],
                                   "to_lat": AIRPORT[0], "to_lng": AIRPORT[1]}).json()
    assert q["distance_km"] == 18.4 and q["duration_min"] == 28
    assert q["route"]["source"] == "2gis" and len(q["route"]["path"]) == 4
    t = db.one("SELECT * FROM tariffs WHERE city_id = ? AND code = 'econom'", city_id(db))
    econom = next(x for x in q["tariffs"] if x["code"] == "econom")
    expected = t["base"] + t["per_km"] * 18.4 + t["per_min"] * 28
    assert econom["price"] in {orders.pricing.round_tenge(expected),
                               orders.pricing.round_tenge(expected * orders.pricing.NIGHT_FACTOR)}
    o = c.post("/api/orders", json=order_body(db)).json()
    assert o["route_source"] == "2gis" and o["distance_km"] == 18.4 and len(o["route_path"]) == 4


def test_suggest_and_reverse(app, db):
    fake = Fake2Gis()
    use_2gis(app, fake)
    c = passenger(app)
    res = c.get(f"/api/geo/suggest?city_id={city_id(db)}&q=Абая").json()
    assert res == [{"name": "Абая проспект, 10", "address": "", "lat": 43.2405, "lng": 76.93}]
    req = fake.requests[-1]
    assert req.url.params["location"] == f"{ALMATY[1]},{ALMATY[0]}"
    assert "items.point" in req.url.params["fields"]
    assert c.get(f"/api/geo/suggest?city_id={city_id(db)}&q=А").json() == []   # слишком коротко
    r = c.get("/api/geo/reverse?lat=43.2389&lng=76.945&lang=kk").json()
    assert r == {"address": "Панфилова, 98"}
    assert fake.requests[-1].url.params["locale"] == "kk_KZ"


def test_suggest_falls_back_to_local_places(app, db):
    use_2gis(app, Fake2Gis(fail=True))
    res = passenger(app).get(f"/api/geo/suggest?city_id={city_id(db)}&q=аэропорт").json()
    assert [p["name"] for p in res] == ["Аэропорт Алматы"]


def test_local_provider_without_key(app, db):
    assert app.state.geo.name == "local"
    c = passenger(app)
    assert c.get(f"/api/geo/suggest?city_id={city_id(db)}&q=медеу").json()[0]["name"] == "Медеу"
    assert c.get("/api/geo/reverse?lat=43.2&lng=76.9").json() == {"address": None}
    o = c.post("/api/orders", json=order_body(db)).json()
    assert o["route_source"] == "estimate" and len(o["route_path"]) == 2


def test_key_never_reaches_browser(app, monkeypatch, tmp_path):
    monkeypatch.setenv("DGIS_API_KEY", "super-secret-key")
    from app.main import create_app
    a = create_app(str(tmp_path / "k.db"), bots=False)
    assert a.state.geo.name == "2gis"
    from fastapi.testclient import TestClient
    html = TestClient(a).get("/ru/").text
    assert "super-secret-key" not in html and '"provider": "2gis"' in html


def test_old_database_is_migrated(tmp_path):
    path = str(tmp_path / "old.db")
    old_schema = dbmod.SCHEMA.replace(
        "    route_path     TEXT,                         -- JSON [[lat, lng], ...] линии маршрута\n", ""
    ).replace("    route_source   TEXT NOT NULL DEFAULT 'estimate', -- 2gis | estimate (по прямой)\n", "")
    conn = sqlite3.connect(path)
    conn.executescript(old_schema)
    conn.close()
    cols = {r[1] for r in dbmod.connect(path).execute("PRAGMA table_info(orders)")}
    assert {"route_path", "route_source"} <= cols


def test_simulator_drives_along_route():
    path = [[43.0, 76.0], [43.0, 76.01], [43.01, 76.01]]
    lat, lng, idx, done = simulator.advance_along(43.0, 76.0, path, 0, 0.5)
    assert not done and idx == 1 and lat == 43.0          # всё ещё на первом отрезке
    lat, lng, idx, done = simulator.advance_along(lat, lng, path, idx, 0.6)
    assert idx == 2 and lng == 76.01                      # повернули на второй отрезок
    *_, done = simulator.advance_along(lat, lng, path, idx, 5)
    assert done


def test_thin_keeps_ends():
    path = [[i, i] for i in range(1000)]
    t = geo.thin(path, 50)
    assert len(t) == 50 and t[0] == [0, 0] and t[-1] == [999, 999]
