import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import recovery
from app.auth import RateLimiter
from app.main import create_app
from app.routes import api_public, api_recovery


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("PRIVATE_DIR", str(tmp_path / "private"))
    api_public.login_limiter = RateLimiter(1000, 60)
    api_recovery.checkin_limiter = RateLimiter(1000, 60)
    return create_app(str(tmp_path / "t.db"))


def login(app, who, pw):
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"login": who, "password": pw}).status_code == 200
    return c


def jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (800, 600), (200, 180, 160)).save(out, "JPEG")
    return out.getvalue()


def test_patient_diary_and_staff_reply(app):
    client = login(app, "+77010000000", "client123")
    r = client.get("/api/me/recoveries").json()[0]  # демо: блефаропластика, 5-й день
    assert r["day_n"] == 5 and r["status"] == "active" and r["today_count"] == 0
    assert r["milestones"][0]["done"] and r["instructions"]

    res = client.post(f"/api/me/recoveries/{r['id']}/checkins",
                      data={"pain": "2", "swelling": "1", "temperature": "36,7", "note": "Всё хорошо"},
                      files=[("photos", ("a.jpg", jpeg(), "image/jpeg"))])
    assert res.status_code == 200 and res.json()["alert"] is False
    r = client.get("/api/me/recoveries").json()[0]
    entry = r["checkins"][0]
    assert r["today_count"] == 1 and entry["temperature"] == 36.7 and len(entry["photos"]) == 1
    assert client.get(f"/api/recovery-photos/{entry['photos'][0]}?thumb=1").status_code == 200

    kim = login(app, "kim", "surgeon123")
    assert kim.post(f"/api/admin/recoveries/{r['id']}/checkins/{entry['id']}/reply",
                    json={"text": "Отлично, так держать"}).status_code == 200
    r = client.get("/api/me/recoveries").json()[0]
    assert r["unread"] and r["checkins"][0]["reply"] == "Отлично, так держать"
    client.post(f"/api/me/recoveries/{r['id']}/read")
    assert not client.get("/api/me/recoveries").json()[0]["unread"]


def test_alerts(app):
    client = login(app, "+77010000000", "client123")
    rid = client.get("/api/me/recoveries").json()[0]["id"]
    res = client.post(f"/api/me/recoveries/{rid}/checkins",
                      data={"pain": "4", "swelling": "2", "flags": "breathing,unknown"}).json()
    assert res["alert"] and res["emergency"] and res["clinic_phone"]
    assert recovery.is_alert(7, None, []) and recovery.is_alert(0, 38.0, []) and not recovery.is_alert(6, 37.9, [])

    kim = login(app, "kim", "surgeon123")
    assert kim.get("/api/admin/me").json()["stats"]["recovery_alerts"] == 1
    row = next(x for x in kim.get("/api/admin/recoveries").json() if x["id"] == rid)
    assert row["alerts"] == 1
    detail = kim.get(f"/api/admin/recoveries/{rid}").json()
    assert detail["checkins"][0]["flags"] == ["breathing"]  # неизвестный флаг отброшен
    assert kim.get("/api/admin/me").json()["stats"]["recovery_alerts"] == 0  # просмотрено


def test_access_and_validation(app):
    client = login(app, "+77010000000", "client123")
    rid = client.get("/api/me/recoveries").json()[0]["id"]
    assert client.post(f"/api/me/recoveries/{rid}/checkins", data={"pain": "11", "swelling": "1"}).status_code == 400
    assert client.post(f"/api/me/recoveries/{rid}/checkins", data={"pain": "1", "swelling": "1", "temperature": "99"}).status_code == 400
    # Чужой хирург и чужой пациент не видят дневник.
    assert login(app, "ahmetova", "surgeon123").get(f"/api/admin/recoveries/{rid}").status_code == 404
    other = TestClient(app)
    other.post("/api/auth/register", json={"name": "Другая", "phone": "+77071112233", "password": "secret1"})
    assert other.post(f"/api/me/recoveries/{rid}/checkins", data={"pain": "1", "swelling": "1"}).status_code == 404
    assert other.get("/api/me/recoveries").json() == []
    for _ in range(recovery.MAX_CHECKINS_PER_DAY):
        client.post(f"/api/me/recoveries/{rid}/checkins", data={"pain": "1", "swelling": "0"})
    assert client.post(f"/api/me/recoveries/{rid}/checkins", data={"pain": "1", "swelling": "0"}).status_code == 429


def test_staff_creates_and_finishes(app):
    admin = login(app, "admin", "admin123")
    today = admin.get("/api/admin/me").json()["clinic"]["today"]
    body = {"phone": "+7 707 111 22 33", "doctor_id": 1, "surgery_date": today, "instructions": "Покой"}
    assert admin.post("/api/admin/recoveries", json=body).json()["detail"]["code"] == "no_client"
    TestClient(app).post("/api/auth/register", json={"name": "Жанна", "phone": "+77071112233", "password": "secret1"})
    rid = admin.post("/api/admin/recoveries", json=body).json()["id"]
    assert admin.post("/api/admin/recoveries", json=body).status_code == 409  # уже есть активное
    detail = admin.get(f"/api/admin/recoveries/{rid}").json()
    assert len(detail["milestones"]) == len(recovery.DEFAULT_MILESTONES) and detail["day_n"] == 0

    patient = login(app, "+77071112233", "secret1")
    assert patient.get("/api/me/recoveries").json()[0]["instructions"] == "Покой"
    admin.post(f"/api/admin/recoveries/{rid}/status", json={"status": "finished"})
    assert patient.post(f"/api/me/recoveries/{rid}/checkins", data={"pain": "1", "swelling": "0"}).status_code == 409
    assert login(app, "kim", "surgeon123").delete(f"/api/admin/recoveries/{rid}").status_code == 403
    assert admin.delete(f"/api/admin/recoveries/{rid}").status_code == 200
    assert patient.get("/api/me/recoveries").json() == []
