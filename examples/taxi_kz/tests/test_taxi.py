from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import orders, pricing, simulator
from app.auth import RateLimiter
from app.main import create_app
from app.routes import api_passenger

ALMATY = (43.2389, 76.8897)
NEAR = (43.2400, 76.8900)          # ~150 м от точки подачи
AIRPORT = (43.3521, 77.0405)


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_SMS", "1")
    for name in ("otp_phone_limiter", "otp_ip_limiter", "login_limiter", "order_limiter",
                 "geo_limiter"):
        setattr(api_passenger, name, RateLimiter(1000, 60))
    return create_app(str(tmp_path / "t.db"), bots=False)


@pytest.fixture
def db(app):
    return app.state.db


def new_client(app):
    return TestClient(app)


def passenger(app, phone="+7 707 123 45 67", name="Асель"):
    c = new_client(app)
    code = c.post("/api/auth/otp", json={"phone": phone}).json()["demo_code"]
    r = c.post("/api/auth/verify", json={"phone": phone, "code": code, "name": name})
    assert r.status_code == 200, r.text
    return c


def driver(app, phone="+77011111111", pos=NEAR, online=True):
    c = new_client(app)
    r = c.post("/api/auth/login", json={"login": phone, "password": "driver123"})
    assert r.status_code == 200, r.text
    if online:
        c.post("/api/driver/online", json={"online": True})
        c.post("/api/driver/location", json={"lat": pos[0], "lng": pos[1]})
    return c


def staff(app, login="alatau", pw="park123"):
    c = new_client(app)
    assert c.post("/api/auth/login", json={"login": login, "password": pw}).status_code == 200
    return c


def city_id(db, slug="almaty"):
    return db.one("SELECT id FROM cities WHERE slug = ?", slug)["id"]


def order_body(db, tariff="econom", to=AIRPORT, **kw):
    body = {"city_id": city_id(db), "tariff": tariff, "from_addr": "Площадь Республики",
            "from_lat": ALMATY[0], "from_lng": ALMATY[1], "payment": "cash"}
    if to:
        body |= {"to_addr": "Аэропорт", "to_lat": to[0], "to_lng": to[1]}
    return body | kw


# --- Цена -------------------------------------------------------------------

def test_price_formula():
    t = {"base": 400, "per_km": 110, "per_min": 20, "min_fare": 700,
         "free_wait_min": 3, "wait_per_min": 40}
    assert pricing.trip_price(t, 10, 25) == 400 + 1100 + 500
    assert pricing.trip_price(t, 0.5, 1) == 700                 # минималка
    assert pricing.trip_price(t, 10, 25, surge=1.5) == 3000
    assert pricing.trip_price(t, 10, 25, night=True) == 2400
    assert pricing.wait_fee(t, 2.9) == 0
    assert pricing.wait_fee(t, 7.5) == 4 * 40


def test_surge():
    assert pricing.surge_for(2, 0) == 1.0          # мало заказов — без повышения
    assert pricing.surge_for(5, 5) == 1.0
    assert pricing.surge_for(10, 2) == 2.0
    assert pricing.surge_for(100, 1) == pricing.MAX_SURGE


def test_quote_all_tariffs(app, db):
    c = new_client(app)
    r = c.post("/api/quote?lang=kk", json={"city_id": city_id(db), "from_lat": ALMATY[0],
                                           "from_lng": ALMATY[1], "to_lat": AIRPORT[0],
                                           "to_lng": AIRPORT[1]})
    q = r.json()
    assert r.status_code == 200
    assert 15 < q["distance_km"] < 30
    codes = [t["code"] for t in q["tariffs"]]
    assert codes == ["econom", "comfort", "business", "minivan"]
    prices = {t["code"]: t["price"] for t in q["tariffs"]}
    assert prices["econom"] < prices["comfort"] < prices["business"]
    assert q["tariffs"][1]["name"] == "Жайлы"


# --- Вход -------------------------------------------------------------------

def test_otp_login_and_wrong_code(app):
    c = new_client(app)
    assert c.post("/api/auth/otp", json={"phone": "123"}).status_code == 400
    r = c.post("/api/auth/otp", json={"phone": "8 (707) 123-45-67"})
    assert r.json()["phone"] == "+77071234567"
    code = r.json()["demo_code"]
    bad = "0000" if code != "0000" else "1111"
    assert c.post("/api/auth/verify", json={"phone": "+77071234567", "code": bad}).status_code == 401
    assert c.post("/api/auth/verify", json={"phone": "+77071234567", "code": code}).status_code == 200
    assert c.get("/api/me").json()["user"]["role"] == "passenger"
    # код одноразовый
    c2 = new_client(app)
    assert c2.post("/api/auth/verify", json={"phone": "+77071234567", "code": code}).status_code == 401


def test_otp_attempts_limited(app):
    c = new_client(app)
    code = c.post("/api/auth/otp", json={"phone": "+77071234567"}).json()["demo_code"]
    bad = "0000" if code != "0000" else "1111"
    for _ in range(5):
        c.post("/api/auth/verify", json={"phone": "+77071234567", "code": bad})
    assert c.post("/api/auth/verify", json={"phone": "+77071234567", "code": code}).status_code == 401


def test_driver_phone_cannot_login_as_passenger(app):
    c = new_client(app)
    code = c.post("/api/auth/otp", json={"phone": "+77011111111"}).json()["demo_code"]
    assert c.post("/api/auth/verify", json={"phone": "+77011111111", "code": code}).status_code == 409


def test_roles_guarded(app, db):
    p = passenger(app)
    assert p.get("/api/driver/state").status_code == 403
    assert p.get("/api/dispatch/overview").status_code == 403
    d = driver(app)
    assert d.post("/api/orders", json=order_body(db)).status_code == 403
    assert new_client(app).get("/api/orders/current").status_code == 401


# --- Полный цикл поездки ----------------------------------------------------

def test_full_trip(app, db):
    p = passenger(app)
    o = p.post("/api/orders", json=order_body(db)).json()
    assert o["status"] == "searching" and o["price"] > 700

    d = driver(app)
    offers = d.get("/api/driver/state").json()["offers"]
    assert [x["id"] for x in offers] == [o["id"]]
    assert offers[0]["pickup_km"] < 1

    assert d.post(f"/api/driver/orders/{o['id']}/accept").json()["status"] == "accepted"
    cur = p.get("/api/orders/current").json()["order"]
    assert cur["driver"]["car"]["plate"] == "101 AAA 02"
    assert cur["eta_min"] >= 1

    # нельзя начать поездку, не приехав
    assert d.post(f"/api/driver/orders/{o['id']}/start").status_code == 409
    d.post(f"/api/driver/orders/{o['id']}/arrived")
    # пассажир вышел через 8 минут: 3 бесплатных, 5 платных
    db.run("UPDATE orders SET arrived_at = ? WHERE id = ?",
           orders.iso(orders.now_utc() - timedelta(minutes=8)), o["id"])
    started = d.post(f"/api/driver/orders/{o['id']}/start").json()
    assert started["status"] == "in_trip" and started["wait_fee"] == 5 * 40
    done = d.post(f"/api/driver/orders/{o['id']}/finish").json()
    assert done["final_price"] == o["price"] + 200

    row = db.one("SELECT commission FROM orders WHERE id = ?", o["id"])
    assert row["commission"] == round(done["final_price"] * 0.10)
    today = d.get("/api/driver/state").json()["today"]
    assert today["trips"] == 1 and today["net"] == done["final_price"] - row["commission"]

    assert p.post(f"/api/orders/{o['id']}/rate", json={"stars": 5}).status_code == 200
    assert p.post(f"/api/orders/{o['id']}/rate", json={"stars": 4}).status_code == 409
    assert orders.driver_rating(db, db.one("SELECT driver_id FROM orders WHERE id = ?",
                                           o["id"])["driver_id"]) == 5


def test_only_one_driver_gets_the_order(app, db):
    p = passenger(app)
    o = p.post("/api/orders", json=order_body(db)).json()
    d1 = driver(app, "+77011111111")
    d2 = driver(app, "+77012222202", pos=(43.2395, 76.8905))
    assert d1.post(f"/api/driver/orders/{o['id']}/accept").status_code == 200
    r = d2.post(f"/api/driver/orders/{o['id']}/accept")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "taken"


def test_driver_cannot_take_two_orders(app, db):
    p1 = passenger(app, "+77070000001")
    p2 = passenger(app, "+77070000002")
    o1 = p1.post("/api/orders", json=order_body(db)).json()
    o2 = p2.post("/api/orders", json=order_body(db)).json()
    d = driver(app)
    assert d.post(f"/api/driver/orders/{o1['id']}/accept").status_code == 200
    assert d.get("/api/driver/state").json()["offers"] == []
    assert d.post(f"/api/driver/orders/{o2['id']}/accept").status_code in (403, 409)


def test_passenger_single_active_order(app, db):
    p = passenger(app)
    assert p.post("/api/orders", json=order_body(db)).status_code == 200
    r = p.post("/api/orders", json=order_body(db))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "has_active"


def test_offer_filters(app, db):
    p = passenger(app)
    o = p.post("/api/orders", json=order_body(db, tariff="business")).json()
    econom_only = driver(app, "+77012222203")                   # Cobalt: только эконом
    assert econom_only.get("/api/driver/state").json()["offers"] == []
    far = driver(app, "+77012222201", pos=(43.289, 76.8897))     # Camry, но в 5,6 км
    assert far.get("/api/driver/state").json()["offers"] == []
    # со временем радиус поиска растёт
    db.run("UPDATE orders SET created_at = ? WHERE id = ?",
           orders.iso(orders.now_utc() - timedelta(seconds=270)), o["id"])
    assert [x["id"] for x in far.get("/api/driver/state").json()["offers"]] == [o["id"]]
    offline = driver(app, "+77011111111", online=False)
    assert offline.get("/api/driver/state").json()["offers"] == []


def test_stale_search_is_cancelled(app, db):
    p = passenger(app)
    o = p.post("/api/orders", json=order_body(db)).json()
    db.run("UPDATE orders SET created_at = ? WHERE id = ?",
           orders.iso(orders.now_utc() - timedelta(minutes=11)), o["id"])
    assert p.get("/api/orders/current").json()["order"] is None
    assert db.one("SELECT cancelled_by FROM orders WHERE id = ?", o["id"])["cancelled_by"] == "system"


def test_cancel_rules(app, db):
    p = passenger(app)
    o = p.post("/api/orders", json=order_body(db)).json()
    d = driver(app)
    d.post(f"/api/driver/orders/{o['id']}/accept")
    # отказ водителя возвращает заказ в поиск
    back = d.post(f"/api/driver/orders/{o['id']}/cancel").json()
    assert back["status"] == "searching" and back["driver"] is None
    other = passenger(app, "+77070000009")
    assert other.post(f"/api/orders/{o['id']}/cancel").status_code == 404
    assert p.post(f"/api/orders/{o['id']}/cancel").json()["status"] == "cancelled"
    assert p.post(f"/api/orders/{o['id']}/cancel").status_code == 409


def test_driver_cannot_go_offline_mid_trip(app, db):
    p = passenger(app)
    o = p.post("/api/orders", json=order_body(db)).json()
    d = driver(app)
    d.post(f"/api/driver/orders/{o['id']}/accept")
    assert d.post("/api/driver/online", json={"online": False}).status_code == 409


# --- Диспетчер --------------------------------------------------------------

def test_dispatch_phone_order_and_assign(app, db):
    s = staff(app)
    d = driver(app)                                  # Ерлан — парк «Алатау»
    body = order_body(db, phone="87075554433", name="Гость") | {"to_lat": None, "to_lng": None,
                                                                 "to_addr": ""}
    o = s.post("/api/dispatch/orders", json=body).json()
    assert o["source"] == "dispatch" and o["phone"] == "+77075554433"
    erlan = db.one("SELECT id FROM users WHERE login = '+77011111111'")["id"]
    foreign = db.one("SELECT id FROM users WHERE login = '+77012222203'")["id"]   # другой парк
    assert s.post(f"/api/dispatch/orders/{o['id']}/assign",
                  json={"driver_id": foreign}).status_code == 403
    r = s.post(f"/api/dispatch/orders/{o['id']}/assign", json={"driver_id": erlan})
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    assert d.get("/api/driver/state").json()["order"]["id"] == o["id"]

    ov = s.get("/api/dispatch/overview").json()
    assert {x["login"] for x in ov["drivers"]} == {"+77011111111", "+77012222201", "+77012222202"}
    assert ov["stats"]["drivers_busy"] == 1 and ov["stats"]["active"] == 1


def test_admin_sees_all_parks(app, db):
    s = staff(app, "admin", "admin123")
    ov = s.get(f"/api/dispatch/overview?city_id={city_id(db)}").json()
    assert len(ov["drivers"]) == 6
    ov = s.get(f"/api/dispatch/overview?city_id={city_id(db, 'astana')}").json()
    assert len(ov["drivers"]) == 2


# --- Симулятор и страницы ---------------------------------------------------

def test_simulator_completes_trip(app, db, monkeypatch):
    monkeypatch.setattr(simulator, "ACCEPT_AFTER_SEC", 0)
    monkeypatch.setattr(simulator.random, "random", lambda: 0)
    p = passenger(app)
    o = p.post("/api/orders", json=order_body(db, to=(43.2450, 76.9000))).json()
    for _ in range(200):
        simulator.tick(db)
        if orders.get_order(db, o["id"])["status"] == "completed":
            break
    assert orders.get_order(db, o["id"])["status"] == "completed"


@pytest.mark.parametrize("path", ["/ru/", "/kk/", "/ru/staff", "/kk/staff"])
def test_pages_render(app, path):
    r = new_client(app).get(path)
    assert r.status_code == 200 and "Jolda" in r.text


def test_staff_pages_redirect(app):
    c = new_client(app)
    assert c.get("/ru/driver", follow_redirects=False).headers["location"] == "/ru/staff"
    d = driver(app, online=False)
    assert d.get("/ru/staff", follow_redirects=False).headers["location"] == "/ru/driver"
    assert d.get("/ru/driver").status_code == 200
    s = staff(app)
    assert s.get("/kk/dispatch").status_code == 200
