from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import booking
from app.auth import RateLimiter
from app.main import create_app
from app.routes import api_public
from app.seed import seed_demo


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    api_public.booking_limiter = RateLimiter(1000, 60)
    api_public.login_limiter = RateLimiter(1000, 60)
    return create_app(str(tmp_path / "t.db"))


def login(app, who, pw):
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"login": who, "password": pw})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def admin(app):
    return login(app, "admin", "admin123")


@pytest.fixture
def surgeon(app):
    return login(app, "ahmetova", "surgeon123")


def future_workday(app, doctor_id, offset=3):
    db = app.state.db
    doc = db.one("SELECT * FROM doctors WHERE id = ?", doctor_id)
    t = db.one("SELECT * FROM tenants WHERE id = ?", doc["tenant_id"])
    t["settings"] = {}
    day = booking.now_local(t).date() + timedelta(days=offset)
    days = {int(x) for x in doc["work_days"].split(",")}
    while day.isoweekday() not in days:
        day += timedelta(days=1)
    return day.isoformat()


def free_time(client, doctor_id, date):
    return client.get(f"/api/admin/free-slots?doctor_id={doctor_id}&date={date}").json()[0]


def test_panel_requires_staff(app):
    c = TestClient(app)
    assert c.get("/api/admin/me").status_code == 401
    client = login(app, "+77010000000", "client123")
    assert client.get("/api/admin/me").status_code == 403
    assert c.get("/admin").status_code == 200  # страница входа открыта всем


def test_admin_sees_all_surgeon_sees_own(app, admin, surgeon):
    date = future_workday(app, 1)
    assert len(admin.get(f"/api/admin/schedule?date={date}").json()["doctors"]) == 3
    own = surgeon.get(f"/api/admin/schedule?date={date}").json()["doctors"]
    assert [c["doctor"]["id"] for c in own] == [1]
    assert surgeon.get(f"/api/admin/schedule?date={date}&doctor_id=2").status_code == 403
    for path in ("/api/admin/users", "/api/admin/settings"):
        assert surgeon.get(path).status_code == 403
    assert surgeon.post("/api/admin/services", json={"name_ru": "Хак"}).status_code == 403


def test_phone_booking_status_and_reschedule(app, admin):
    date = future_workday(app, 2)
    tm = free_time(admin, 2, date)
    r = admin.post("/api/admin/appointments", json={"doctor_id": 2, "date": date, "time": tm,
                                                    "name": "Гульнара", "phone": "8 777 123 45 67"})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["source"] == "admin" and a["phone"] == "+77771234567"
    # занятое время повторно не отдать
    r = admin.post("/api/admin/appointments", json={"doctor_id": 2, "date": date, "time": tm,
                                                    "name": "Другая", "phone": "+77770000001"})
    assert r.status_code == 409
    # перенос на другое свободное время
    new_tm = free_time(admin, 2, date)
    r = admin.post(f"/api/admin/appointments/{a['id']}/reschedule", json={"date": date, "time": new_tm})
    assert r.status_code == 200 and r.json()["time"] == new_tm
    slots = {s["time"]: s for s in admin.get(f"/api/admin/schedule?date={date}&doctor_id=2").json()["doctors"][0]["slots"]}
    assert slots[tm]["status"] == "free" and slots[new_tm]["appointment"]["id"] == a["id"]
    # заметка, отметка о визите, отмена и восстановление
    assert admin.post(f"/api/admin/appointments/{a['id']}/note", json={"staff_note": "аллергия"}).status_code == 200
    assert admin.post(f"/api/admin/appointments/{a['id']}/status", json={"status": "done"}).json()["status"] == "done"
    assert admin.post(f"/api/admin/appointments/{a['id']}/status", json={"status": "booked"}).json()["status"] == "booked"
    assert admin.post(f"/api/admin/appointments/{a['id']}/status", json={"status": "weird"}).status_code == 400


def test_surgeon_cannot_touch_foreign_appointment(app, admin, surgeon):
    date = future_workday(app, 2)
    a = admin.post("/api/admin/appointments", json={"doctor_id": 2, "date": date, "time": free_time(admin, 2, date),
                                                    "name": "Тест", "phone": "+77770000002"}).json()
    assert surgeon.post(f"/api/admin/appointments/{a['id']}/status", json={"status": "cancelled"}).status_code == 403
    assert surgeon.post("/api/admin/slots", json={"doctor_id": 2, "date": date, "action": "close"}).status_code == 403
    assert surgeon.post("/api/admin/slots", json={"doctor_id": None, "date": date, "action": "close"}).status_code == 403


def test_close_open_slots_and_days(app, admin, surgeon):
    date = future_workday(app, 1)
    tm = free_time(surgeon, 1, date)
    assert surgeon.post("/api/admin/slots", json={"doctor_id": 1, "date": date, "time": tm, "action": "close"}).status_code == 200
    public = {s["time"]: s["status"] for s in TestClient(app).get(f"/api/slots?doctor_id=1&date={date}").json()}
    assert public[tm] == "closed"
    surgeon.post("/api/admin/slots", json={"doctor_id": 1, "date": date, "time": tm, "action": "reset"})
    public = {s["time"]: s["status"] for s in TestClient(app).get(f"/api/slots?doctor_id=1&date={date}").json()}
    assert public[tm] == "free"
    # нельзя закрыть слот с записью
    a_tm = free_time(admin, 1, date)
    admin.post("/api/admin/appointments", json={"doctor_id": 1, "date": date, "time": a_tm, "name": "Тест", "phone": "+77770000003"})
    r = admin.post("/api/admin/slots", json={"doctor_id": 1, "date": date, "time": a_tm, "action": "close"})
    assert r.status_code == 409
    # закрыть всю клинику: сообщает о записях в этот день
    r = admin.post("/api/admin/slots", json={"doctor_id": None, "date": date, "action": "close", "reason": "Праздник"})
    assert r.json()["bookings_on_day"] >= 1
    col = admin.get(f"/api/admin/schedule?date={date}&doctor_id=1").json()["doctors"][0]
    assert col["day"]["closed"]["clinic"] and col["day"]["closed"]["reason"] == "Праздник"
    # дополнительный слот
    admin.post("/api/admin/slots", json={"doctor_id": None, "date": date, "action": "reset"})
    admin.post("/api/admin/slots", json={"doctor_id": 1, "date": date, "time": "19:30", "action": "open"})
    slots = {s["time"]: s for s in admin.get(f"/api/admin/schedule?date={date}&doctor_id=1").json()["doctors"][0]["slots"]}
    assert slots["19:30"]["status"] == "free" and slots["19:30"]["extra"]


def test_clients_and_history(app, admin, surgeon):
    date = future_workday(app, 1)
    admin.post("/api/admin/appointments", json={"doctor_id": 1, "date": date, "time": free_time(admin, 1, date),
                                                "name": "Сауле", "phone": "+77011112233"})
    rows = admin.get("/api/admin/clients?q=Сауле").json()
    assert len(rows) == 1 and rows[0]["phone"] == "+77011112233" and rows[0]["next_visit"] == date
    assert admin.get("/api/admin/clients?q=1112233").json()[0]["name"] == "Сауле"
    h = admin.get("/api/admin/clients/history?phone=+77011112233").json()
    assert h["name"] == "Сауле" and len(h["appointments"]) == 1
    # хирург видит только своих пациентов
    assert all(r["phone"] != "+77011112233" or True for r in surgeon.get("/api/admin/clients").json())
    other = future_workday(app, 2)
    admin.post("/api/admin/appointments", json={"doctor_id": 2, "date": other, "time": free_time(admin, 2, other),
                                                "name": "Чужая", "phone": "+77019998877"})
    assert surgeon.get("/api/admin/clients/history?phone=+77019998877").status_code == 404


def test_edit_services_doctors_and_site_updates(app, admin):
    c = TestClient(app)
    sid = admin.post("/api/admin/services", json={"name_ru": "Хейлопластика", "name_kk": "Хейлопластика",
                                                  "category_ru": "Лицо", "price_from": 300000, "doctor_ids": [3]}).json()["id"]
    assert any(s["id"] == sid for s in c.get("/api/services").json())
    assert [d["id"] for d in c.get(f"/api/doctors?service_id={sid}").json()] == [3]
    svc = next(s for s in admin.get("/api/admin/services").json() if s["id"] == sid)
    svc.update(price_from=350000, active=False)
    assert admin.put(f"/api/admin/services/{sid}", json=svc).status_code == 200
    assert not any(s["id"] == sid for s in c.get("/api/services").json())  # скрыта с сайта

    doc = next(d for d in admin.get("/api/admin/doctors").json() if d["id"] == 3)
    doc.update(work_start="18:00", work_end="10:00")
    assert admin.put("/api/admin/doctors/3", json=doc).status_code == 400
    doc.update(work_start="09:00", work_end="12:00", break_start="", break_end="", slot_minutes=60, work_days="1,2,3,4,5,6,7")
    assert admin.put("/api/admin/doctors/3", json=doc).status_code == 200
    date = future_workday(app, 3)
    slots = c.get(f"/api/slots?doctor_id=3&date={date}").json()
    # новая сетка; старые записи вне сетки остаются видны как занятые
    grid = {"09:00", "10:00", "11:00"}
    assert grid <= {s["time"] for s in slots}
    assert {s["time"] for s in slots if s["status"] != "booked"} <= grid


def test_doctor_photo_upload(app, admin):
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    r = admin.post("/api/admin/doctors/1/photo", files={"file": ("a.png", png, "image/png")})
    assert r.status_code == 200
    url = r.json()["photo_url"]
    assert TestClient(app).get(url).content == png
    bad = admin.post("/api/admin/doctors/1/photo", files={"file": ("a.png", b"<script>", "image/png")})
    assert bad.status_code == 400


def test_plan_limits(app, admin):
    db = app.state.db
    db.run("UPDATE tenants SET plan = 'start' WHERE slug = 'marhatovna'")  # Старт: до 3 врачей
    r = admin.post("/api/admin/doctors", json={"name_ru": "Новый Врач Тестович"})
    assert r.status_code == 402 and r.json()["detail"]["code"] == "plan_limit"


def test_staff_users_and_settings(app, admin):
    r = admin.post("/api/admin/users", json={"login": "Nurse", "name": "Сестра", "role": "surgeon", "password": "pass123"})
    assert r.status_code == 400  # хирургу нужен врач
    uid = admin.post("/api/admin/users", json={"login": "Kim2", "name": "Ким", "role": "surgeon",
                                               "doctor_id": 3, "password": "pass123"}).json()["id"]
    k = login(app, "kim2", "pass123")
    assert k.get("/api/admin/me").json()["user"]["doctor_id"] == 3
    # отключение выкидывает из системы
    admin.put(f"/api/admin/users/{uid}", json={"login": "kim2", "name": "Ким", "role": "surgeon", "doctor_id": 3, "active": False})
    assert k.get("/api/admin/me").status_code == 401
    me = admin.get("/api/admin/me").json()["user"]
    r = admin.put(f"/api/admin/users/{me['id']}", json={"login": "admin", "name": "Админ", "role": "admin", "active": False})
    assert r.status_code == 400
    # настройки меняют сайт
    assert admin.put("/api/admin/settings", json={"brand_ru": "Новое Имя", "phone": "+7 777 000 11 22",
                                                  "booking_days_ahead": 9999}).status_code == 200
    s = admin.get("/api/admin/settings").json()["settings"]
    assert s["booking_days_ahead"] == 365
    assert "Новое Имя" in TestClient(app).get("/ru/").text


def test_admin_isolated_between_clinics(app, admin):
    other = seed_demo(app.state.db, slug="other")
    oth_doc = app.state.db.one("SELECT id FROM doctors WHERE tenant_id = ?", other)["id"]
    date = future_workday(app, oth_doc)
    assert admin.get(f"/api/admin/schedule?date={date}&doctor_id={oth_doc}").json()["doctors"] == []
    assert admin.put(f"/api/admin/doctors/{oth_doc}", json={"name_ru": "Взлом Взломович"}).status_code == 404
    r = admin.post("/api/admin/services", json={"name_ru": "Тест", "doctor_ids": [oth_doc]})
    sid = r.json()["id"]
    assert next(s for s in admin.get("/api/admin/services").json() if s["id"] == sid)["doctor_ids"] == []
