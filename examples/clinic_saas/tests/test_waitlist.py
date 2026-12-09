from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import booking, notify
from app.auth import RateLimiter
from app.main import create_app
from app.routes import api_public


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("PRIVATE_DIR", str(tmp_path / "private"))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    api_public.login_limiter = RateLimiter(1000, 60)
    api_public.booking_limiter = RateLimiter(1000, 60)
    return create_app(str(tmp_path / "t.db"))


def client(app, phone, name="Пациент Тест"):
    c = TestClient(app)
    assert c.post("/api/auth/register", json={"name": name, "phone": phone, "password": "secret1"}).status_code == 200
    return c


def tenant(app):
    t = dict(app.state.db.one("SELECT * FROM tenants"))
    import json
    t["settings"] = json.loads(t["settings"])
    return t


def free_slot(app, doctor_id):
    db, t = app.state.db, tenant(app)
    doc = booking.get_doctor(db, t, doctor_id)
    d = booking.now_local(t).date() + timedelta(days=2)
    for _ in range(20):
        free = [s["time"] for s in booking.day_slots(db, t, doc, d.isoformat()) if s["status"] == "free"]
        if free:
            return d.isoformat(), free[0]
        d += timedelta(days=1)


def test_cancel_offers_slot_to_waitlist(app):
    db = app.state.db
    did = db.one("SELECT id FROM doctors WHERE name_ru LIKE 'Ким%'")["id"]
    day, tm = free_slot(app, did)
    first = client(app, "+77050000001", "Первая Пациентка")
    r = first.post("/api/appointments", json={"doctor_id": did, "date": day, "time": tm, "name": "Первая",
                                              "phone": "+77050000001", "consent": True})
    appt_id = r.json()["id"]

    waiting = client(app, "+77050000002", "Ждущая Пациентка")
    assert waiting.post("/api/me/waitlist", json={"doctor_id": did, "date_from": day, "date_to": day}).status_code == 200
    # Пока окна заняты/без отмены — проверяем, что после отмены появится именно это время
    before = {(o["date"], o["time"]) for w in waiting.get("/api/me/waitlist").json() for o in w["offers"]}
    assert (day, tm) not in before

    assert first.post(f"/api/me/appointments/{appt_id}/cancel").status_code == 200
    offers = [o for w in waiting.get("/api/me/waitlist").json() for o in w["offers"] if (o["date"], o["time"]) == (day, tm)]
    assert len(offers) == 1

    r = waiting.post(f"/api/me/waitlist/offers/{offers[0]['id']}/accept", json={"lang": "ru"})
    assert r.status_code == 200
    a = db.one("SELECT * FROM appointments WHERE id = ?", r.json()["id"])
    assert a["source"] == "waitlist" and a["phone"] == "+77050000002" and a["status"] == "booked"
    assert waiting.get("/api/me/waitlist").json() == []  # запись состоялась — ожидание закрыто


def test_waitlist_validation_and_admin(app):
    c = client(app, "+77050000003")
    assert c.post("/api/me/waitlist", json={"date_from": "2020-01-01", "date_to": "2020-01-05"}).status_code == 400
    t = tenant(app)
    today = booking.now_local(t).date()
    body = {"date_from": today.isoformat(), "date_to": (today + timedelta(days=10)).isoformat()}
    for _ in range(3):
        assert c.post("/api/me/waitlist", json=body).status_code == 200
    assert c.post("/api/me/waitlist", json=body).status_code == 400  # не больше трёх
    adm = TestClient(app)
    adm.post("/api/auth/login", json={"login": "admin", "password": "admin123"})
    rows = adm.get("/api/admin/waitlist").json()
    assert len([r for r in rows if r["client_phone"] == "+77050000003"]) == 3


def test_offer_taken_by_someone_else(app):
    db = app.state.db
    did = db.one("SELECT id FROM doctors WHERE name_ru LIKE 'Ким%'")["id"]
    day, tm = free_slot(app, did)
    w = client(app, "+77050000004")
    w.post("/api/me/waitlist", json={"doctor_id": did, "date_from": day, "date_to": day})
    offer = next(o for e in w.get("/api/me/waitlist").json() for o in e["offers"] if o["time"] == tm)
    other = TestClient(app)
    other.post("/api/appointments", json={"doctor_id": did, "date": day, "time": tm, "name": "Другой",
                                          "phone": "+77050000005", "consent": True})
    assert all(o["time"] != tm for e in w.get("/api/me/waitlist").json() for o in e["offers"])  # уже не предлагается
    assert w.post(f"/api/me/waitlist/offers/{offer['id']}/accept", json={}).status_code == 400


def test_video_consultation(app):
    db = app.state.db
    did = db.one("SELECT id FROM doctors WHERE name_ru LIKE 'Ким%'")["id"]
    day, tm = free_slot(app, did)
    c = client(app, "+77050000006")
    r = c.post("/api/appointments", json={"doctor_id": did, "date": day, "time": tm, "name": "Видео",
                                          "phone": "+77050000006", "consent": True, "video": True}).json()
    assert r["video_url"].startswith("https://meet.jit.si/marhatovna-")
    mine = c.get("/api/me/appointments").json()
    assert mine[0]["video_url"] == r["video_url"]
    kim = TestClient(app)
    kim.post("/api/auth/login", json={"login": "kim", "password": "surgeon123"})
    assert kim.post(f"/api/admin/appointments/{r['id']}/video", json={"on": False}).json()["video_url"] is None
    seit = TestClient(app)
    seit.post("/api/auth/login", json={"login": "seitkali", "password": "surgeon123"})
    assert seit.post(f"/api/admin/appointments/{r['id']}/video", json={"on": True}).status_code == 403


def test_telegram_disabled_without_token(app):
    assert notify.send(tenant(app), "x") is False
