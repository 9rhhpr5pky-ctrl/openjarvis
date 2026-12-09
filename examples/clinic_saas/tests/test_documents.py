import pytest
from fastapi.testclient import TestClient

from app.auth import RateLimiter
from app.main import create_app
from app.routes import api_documents, api_public


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("PRIVATE_DIR", str(tmp_path / "private"))
    api_public.login_limiter = RateLimiter(1000, 60)
    api_documents.sign_limiter = RateLimiter(1000, 60)
    return create_app(str(tmp_path / "t.db"))


def login(app, who, pw):
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"login": who, "password": pw}).status_code == 200
    return c


def register(app, phone="+77071112233"):
    c = TestClient(app)
    assert c.post("/api/auth/register", json={"name": "Жанна Ахметова", "phone": phone, "password": "secret1"}).status_code == 200
    return c


def test_estimate_flow(app):
    pat = register(app)
    adm = login(app, "admin", "admin123")
    sid = adm.get("/api/admin/services").json()[4]["id"]
    eid = adm.post("/api/admin/estimates", json={"phone": "+7 707 111 22 33", "service_id": sid}).json()["id"]
    e = adm.get(f"/api/admin/estimates/{eid}").json()
    assert e["status"] == "draft" and len(e["items"]) == 6 and e["total"] == sum(i["price"] for i in e["items"])
    assert pat.get("/api/me/documents").json()["estimates"] == []  # черновик пациенту не виден

    items = [{"title": "Ринопластика", "qty": 1, "price": "900 000"}, {"title": "Анализы", "qty": 2, "price": 10000},
             {"title": "", "qty": 1, "price": 5}]
    r = adm.put(f"/api/admin/estimates/{eid}", json={"title": "Смета", "items": items, "valid_until": "2027-01-31", "notes": ""})
    assert r.json()["total"] == 920000
    assert adm.put(f"/api/admin/estimates/{eid}", json={"title": "Смета", "items": [{"title": "x", "price": "abc"}]}).status_code == 400
    adm.post(f"/api/admin/estimates/{eid}/send")
    mine = pat.get("/api/me/documents").json()["estimates"]
    assert mine[0]["status"] == "sent" and mine[0]["total"] == 920000

    pat.post(f"/api/me/estimates/{eid}/decision", json={"accept": False, "comment": "Входит ли бельё?"})
    assert adm.get(f"/api/admin/estimates/{eid}").json()["client_comment"] == "Входит ли бельё?"
    assert pat.post(f"/api/me/estimates/{eid}/decision", json={"accept": True}).status_code == 200
    # Принятую смету клиника изменить не может
    assert adm.put(f"/api/admin/estimates/{eid}", json={"title": "Смета", "items": items}).status_code == 409
    assert pat.post(f"/api/me/estimates/{eid}/decision", json={"accept": False}).status_code == 409
    assert pat.get(f"/ru/doc/estimate/{eid}").status_code == 200


def test_estimate_access(app):
    register(app)
    other = register(app, "+77079998877")
    kim = login(app, "kim", "surgeon123")
    eid = kim.post("/api/admin/estimates", json={"phone": "+77071112233"}).json()["id"]
    kim.post(f"/api/admin/estimates/{eid}/send")
    assert login(app, "seitkali", "surgeon123").get(f"/api/admin/estimates/{eid}").status_code == 404
    assert other.post(f"/api/me/estimates/{eid}/decision", json={"accept": True}).status_code == 404
    assert other.get(f"/ru/doc/estimate/{eid}").status_code == 404
    assert TestClient(app).get("/api/me/documents").status_code == 401


def test_consent_sign(app):
    pat = register(app)
    adm = login(app, "admin", "admin123")
    sid = adm.get("/api/admin/services").json()[4]["id"]
    assert adm.get("/api/admin/consents/template", params={"phone": "+77071112233"}).status_code == 400
    tpl = adm.get("/api/admin/consents/template", params={"phone": "+77071112233", "lang": "ru", "service_id": sid}).json()
    assert "Жанна Ахметова" in tpl["body"]
    cid = adm.post("/api/admin/consents", json={"phone": "+77071112233", **tpl}).json()["id"]
    con = pat.get("/api/me/documents").json()["consents"][0]
    assert con["status"] == "pending"

    url = f"/api/me/consents/{cid}/sign"
    assert pat.post(url, json={"full_name": "Ахметова Жанна", "password": "secret1", "agree": False}).status_code == 400
    assert pat.post(url, json={"full_name": "Ахметова Жанна", "password": "wrong!", "agree": True}).status_code == 401
    r = pat.post(url, json={"full_name": "Ахметова  Жанна", "password": "secret1", "agree": True},
                 headers={"user-agent": "test-phone"})
    assert r.status_code == 200
    row = app.state.db.one("SELECT * FROM consents WHERE id = ?", cid)
    assert row["status"] == "signed" and row["signed_name"] == "Ахметова Жанна" and row["signed_ua"] == "test-phone"
    assert pat.post(url, json={"full_name": "Ахметова Жанна", "password": "secret1", "agree": True}).status_code == 409
    assert adm.delete(f"/api/admin/consents/{cid}").status_code == 409  # подписанное не удаляется
    page = pat.get(f"/ru/doc/consent/{cid}").text
    assert row["body_hash"] in page and "Подписано электронно" in page


def test_tampered_consent_not_signed(app):
    pat = register(app)
    adm = login(app, "admin", "admin123")
    sid = adm.get("/api/admin/services").json()[1]["id"]
    tpl = adm.get("/api/admin/consents/template", params={"phone": "+77071112233", "service_id": sid}).json()
    cid = adm.post("/api/admin/consents", json={"phone": "+77071112233", **tpl}).json()["id"]
    app.state.db.run("UPDATE consents SET body = body || ' и ещё пункт' WHERE id = ?", cid)
    r = pat.post(f"/api/me/consents/{cid}/sign", json={"full_name": "Ахметова Жанна", "password": "secret1", "agree": True})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "tampered"


def test_start_plan_has_no_documents(app):
    app.state.db.run("UPDATE tenants SET plan = 'start'")
    assert login(app, "admin", "admin123").get("/api/admin/estimates").status_code == 403
