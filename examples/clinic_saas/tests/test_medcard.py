import pytest
from fastapi.testclient import TestClient

from app import medcard
from app.auth import RateLimiter
from app.main import create_app
from app.routes import api_public


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("PRIVATE_DIR", str(tmp_path / "private"))
    api_public.login_limiter = RateLimiter(1000, 60)
    return create_app(str(tmp_path / "t.db"))


def login(app, who, pw):
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"login": who, "password": pw}).status_code == 200
    return c


def test_health_form_encrypted_and_flags(app):
    c = TestClient(app)
    c.post("/api/auth/register", json={"name": "Жанна", "phone": "+77071112233", "password": "secret1"})
    assert c.get("/api/me/health").json() is None
    r = c.put("/api/me/health", json={"answers": {
        "conditions": ["clotting", "bogus"], "smoking": "yes", "anticoagulants": "yes", "pregnancy": "maybe",
        "allergies": "Латекс", "height": "160", "weight": "80", "extra": "x"}})
    assert set(r.json()["flags"]) == {"smoking", "anticoagulants", "clotting", "bmi", "allergy"}
    a = c.get("/api/me/health").json()["answers"]
    assert a["conditions"] == ["clotting"] and a["pregnancy"] == "" and "extra" not in a
    raw = app.state.db.one("SELECT data FROM health_forms")["data"]
    assert b"Latex" not in raw and "Латекс".encode() not in raw  # хранится зашифрованно


def test_staff_access_to_medcard(app):
    phone = "%2B77010000000"
    seit = login(app, "seitkali", "surgeon123")  # оперировал Айгерим (демо)
    mc = seit.get(f"/api/admin/medcard?phone={phone}").json()
    assert "Есть аллергия" in mc["health"]["flags"] and len(mc["implants"]) == 2
    # Хирург без связи с пациентом медкарту не видит
    TestClient(app).post("/api/auth/register", json={"name": "Новый Пациент", "phone": "+77079990011", "password": "secret1"})
    assert login(app, "ahmetova", "surgeon123").get("/api/admin/medcard?phone=%2B77079990011").status_code == 404
    assert login(app, "admin", "admin123").get(f"/api/admin/medcard?phone={phone}").status_code == 200
    assert TestClient(app).get(f"/api/admin/medcard?phone={phone}").status_code == 401


def test_implant_passport_and_recall_search(app):
    admin = login(app, "admin", "admin123")
    body = {"phone": "+77020000000", "surgery_date": "2026-11-01", "kind": "Имплант подбородка",
            "manufacturer": "RecallCo", "model": "X1", "serial": "LOT-BAD-7"}
    assert admin.post("/api/admin/implants", json=body).status_code == 200
    found = admin.get("/api/admin/implants?q=lot-bad").json()
    assert len(found) == 1 and found[0]["client_phone"] == "+77020000000"
    assert login(app, "ahmetova", "surgeon123").get("/api/admin/implants?q=lot-bad").json() == []

    client = login(app, "+77010000000", "client123")
    assert {i["serial"] for i in client.get("/api/me/implants").json()} == {"LOT-2026-041", "LOT-2026-042"}
    page = client.get("/ru/implants")
    assert page.status_code == 200 and "LOT-2026-041" in page.text and page.headers["cache-control"] == "no-store"
    assert TestClient(app).get("/ru/implants", follow_redirects=False).status_code == 302


def test_outcome_rating(app):
    client = login(app, "+77010000000", "client123")
    rs = client.get("/api/me/recoveries").json()
    past = next(r for r in rs if r["status"] == "finished")
    active = next(r for r in rs if r["status"] == "active")
    assert past["rating_due"] == 6 and active["rating_due"] is None
    assert client.post(f"/api/me/recoveries/{active['id']}/rating", json={"month": 1, "score": 9}).status_code == 400
    assert client.post(f"/api/me/recoveries/{past['id']}/rating", json={"month": 6, "score": 10, "comment": "Супер"}).status_code == 200
    past = next(r for r in client.get("/api/me/recoveries").json() if r["id"] == past["id"])
    assert past["rating_due"] is None and [x["month"] for x in past["ratings"]] == [1, 3, 6]


def test_bmi_flag():
    assert "bmi" in medcard.flags(medcard.clean({"height": "150", "weight": "70"}))
    assert "bmi" not in medcard.flags(medcard.clean({"height": "170", "weight": "60"}))
