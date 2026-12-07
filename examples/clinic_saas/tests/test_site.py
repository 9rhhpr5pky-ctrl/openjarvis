from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import booking
from app.auth import RateLimiter
from app.main import create_app
from app.routes import api_public
from app.seed import seed_demo


@pytest.fixture
def app(tmp_path):
    api_public.booking_limiter = RateLimiter(1000, 60)
    api_public.login_limiter = RateLimiter(1000, 60)
    return create_app(str(tmp_path / "t.db"))


@pytest.fixture
def client(app):
    return TestClient(app)


def tenant(app, slug="marhatovna"):
    t = app.state.db.one("SELECT * FROM tenants WHERE slug = ?", slug)
    t["settings"] = {"min_lead_minutes": 0, "booking_days_ahead": 30}
    return t


def first_free(client, doctor_id):
    for day in client.get(f"/api/availability?doctor_id={doctor_id}&days=30").json():
        if day["free"]:
            slots = client.get(f"/api/slots?doctor_id={doctor_id}&date={day['date']}").json()
            return day["date"], next(s["time"] for s in slots if s["status"] == "free")
    raise AssertionError("нет свободных слотов")


def book(client, doctor_id, service_id, date, time, phone="+7 701 555 44 33", **kw):
    return client.post("/api/appointments", json=dict(
        doctor_id=doctor_id, service_id=service_id, date=date, time=time, name="Тест",
        phone=phone, consent=True, **kw))


def test_pages_render_in_both_languages(client):
    for lang, word in (("ru", "Хирурги"), ("kk", "Хирургтар")):
        r = client.get(f"/{lang}/")
        assert r.status_code == 200 and word in r.text and "блефаропластика" in r.text.lower()
        assert client.get(f"/{lang}/booking").status_code == 200
    assert client.get("/en/").status_code == 404
    # язык запоминается в cookie
    assert client.get("/", follow_redirects=False).headers["location"] == "/kk/"
    client.cookies.clear()
    assert client.get("/", follow_redirects=False).headers["location"] == "/ru/"


def test_services_and_doctors_filtered_by_service(client):
    services = client.get("/api/services?lang=kk").json()
    lipo = next(s for s in services if s["name"].startswith("Липосакция"))
    names = {d["name"] for d in client.get(f"/api/doctors?service_id={lipo['id']}&lang=ru").json()}
    assert "Ахметова Динара Маратовна" not in names and "Сейткали Нурлан Ерланович" in names


def test_booking_and_busy_slot_cannot_be_taken(client):
    doc = client.get("/api/doctors").json()[0]
    svc = client.get(f"/api/services").json()[0]
    date, time = first_free(client, doc["id"])
    r = book(client, doc["id"], svc["id"], date, time)
    assert r.status_code == 200, r.text
    slots = {s["time"]: s["status"] for s in client.get(f"/api/slots?doctor_id={doc['id']}&date={date}").json()}
    assert slots[time] == "booked"
    r2 = book(client, doc["id"], svc["id"], date, time, phone="+77015550000")
    assert r2.status_code == 409 and r2.json()["detail"]["code"] == "slot_taken"


def test_service_must_belong_to_doctor(client):
    services = {s["name"]: s["id"] for s in client.get("/api/services").json()}
    doc = next(d for d in client.get("/api/doctors").json() if d["name"].startswith("Ахметова"))
    date, time = first_free(client, doc["id"])
    r = book(client, doc["id"], services["Абдоминопластика"], date, time)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_service"


def test_validation(client):
    doc = client.get("/api/doctors").json()[0]
    date, time = first_free(client, doc["id"])
    assert book(client, doc["id"], None, date, time, phone="123").json()["detail"]["code"] == "bad_phone"
    r = client.post("/api/appointments", json=dict(doctor_id=doc["id"], date=date, time=time,
                                                   name="Тест", phone="+77015554433", consent=False))
    assert r.json()["detail"]["code"] == "no_consent"
    assert book(client, doc["id"], None, date, "03:17").json()["detail"]["code"] == "slot_taken"


def test_closed_day_and_extra_open_slot(app):
    db = app.state.db
    t = tenant(app)
    doc = db.one("SELECT * FROM doctors WHERE tenant_id = ? ORDER BY id", t["id"])
    day = booking.now_local(t).date() + timedelta(days=3)
    while day.isoweekday() not in {int(x) for x in doc["work_days"].split(",")}:
        day += timedelta(days=1)
    db.run("INSERT INTO slot_overrides(tenant_id, doctor_id, date, kind) VALUES (?,?,?,'closed')",
           t["id"], doc["id"], day.isoformat())
    assert all(s["status"] in ("closed", "booked") for s in booking.day_slots(db, t, doc, day.isoformat()))
    # открыть дополнительный слот в выходной
    off = day + timedelta(days=1)
    while off.isoweekday() in {int(x) for x in doc["work_days"].split(",")}:
        off += timedelta(days=1)
    assert booking.day_slots(db, t, doc, off.isoformat()) == []
    db.run("INSERT INTO slot_overrides(tenant_id, doctor_id, date, time, kind) VALUES (?,?,?,'19:00','open')",
           t["id"], doc["id"], off.isoformat())
    assert booking.day_slots(db, t, doc, off.isoformat()) == [{"time": "19:00", "status": "free"}]


def test_break_is_not_bookable(app):
    db = app.state.db
    t = tenant(app)
    doc = db.one("SELECT * FROM doctors WHERE tenant_id = ? ORDER BY id", t["id"])
    times = booking._grid(doc)
    assert times[0] == "10:00" and not any("13:00" <= x < "14:00" for x in times)


def test_tenants_are_isolated(app, client):
    db = app.state.db
    other = seed_demo(db, slug="otherclinic")
    db.run("UPDATE tenants SET domain = 'other.kz' WHERE id = ?", other)
    other_doc = db.one("SELECT id FROM doctors WHERE tenant_id = ?", other)["id"]
    # Через домен основной клиники нельзя записаться к врачу другой клиники
    assert client.get(f"/api/availability?doctor_id={other_doc}").status_code == 404
    c2 = TestClient(app, base_url="http://other.kz")
    assert c2.get(f"/api/availability?doctor_id={other_doc}").status_code == 200
    # Сессия одной клиники не действует в другой
    client.post("/api/auth/login", json={"login": "+77010000000", "password": "client123"})
    c2.cookies = client.cookies
    assert c2.get("/api/me").json() is None


def test_cabinet_flow(client):
    doc = client.get("/api/doctors").json()[1]
    date, time = first_free(client, doc["id"])
    r = book(client, doc["id"], None, date, time, phone="+77075551122", password="secret12")
    assert r.status_code == 200
    me = client.get("/api/me").json()
    assert me["login"] == "+77075551122" and me["role"] == "client"
    items = client.get("/api/me/appointments").json()
    assert len(items) == 1 and items[0]["upcoming"]
    assert client.post(f"/api/me/appointments/{items[0]['id']}/cancel").json() == {"ok": True}
    assert client.get("/api/me/appointments").json()[0]["status"] == "cancelled"
    # слот снова свободен
    slots = {s["time"]: s["status"] for s in client.get(f"/api/slots?doctor_id={doc['id']}&date={date}").json()}
    assert slots[time] == "free"
    client.post("/api/auth/logout")
    assert client.get("/api/me/appointments").status_code == 401


def test_client_cannot_cancel_foreign_appointment(client):
    doc = client.get("/api/doctors").json()[0]
    date, time = first_free(client, doc["id"])
    appt_id = book(client, doc["id"], None, date, time).json()["id"]
    client.post("/api/auth/login", json={"login": "8 701 000 00 00", "password": "client123"})
    assert client.post(f"/api/me/appointments/{appt_id}/cancel").status_code == 404


def test_login_errors(client):
    r = client.post("/api/auth/login", json={"login": "+77010000000", "password": "wrong"})
    assert r.status_code == 401
    r = client.post("/api/auth/register", json={"name": "Аня", "phone": "+77010000000", "password": "123456"})
    assert r.status_code == 409
