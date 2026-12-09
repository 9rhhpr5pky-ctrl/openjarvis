import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import consult
from app.auth import RateLimiter
from app.main import create_app
from app.routes import api_consult, api_public


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("PRIVATE_DIR", str(tmp_path / "private"))
    api_public.login_limiter = RateLimiter(1000, 60)
    api_consult.create_limiter = RateLimiter(1000, 60)
    return create_app(str(tmp_path / "t.db"))


def login(app, who, pw):
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"login": who, "password": pw}).status_code == 200
    return c


def jpeg_with_gps() -> bytes:
    img = Image.new("RGB", (3000, 2000), (200, 170, 150))
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"          # Make
    exif[0x8825] = {2: (43.0, 15.0, 0.0)}  # GPSInfo: широта
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif)
    return out.getvalue()


def files(*blobs):
    return [("photos", (f"p{i}.jpg", b, "image/jpeg")) for i, b in enumerate(blobs)]


DESC = "Хочу убрать мешки под глазами, операций не было."


def test_guest_creates_consultation_and_account(app, tmp_path):
    c = TestClient(app)
    raw = jpeg_with_gps()
    r = c.post("/api/consultations", data={"description": DESC, "consent": "true", "name": "Асель",
                                          "phone": "8 777 123 45 67", "password": "secret1"}, files=files(raw))
    assert r.status_code == 200, r.text
    mine = c.get("/api/me/consultations").json()  # сразу вошли в новый кабинет
    assert len(mine) == 1 and mine[0]["status"] == "new" and mine[0]["messages"][0]["text"] == DESC

    # На диске — только зашифрованные файлы со случайными именами.
    stored = list((tmp_path / "private").rglob("*.bin"))
    assert len(stored) == 2 * (1 + 6)  # новое фото + 6 демо-фото, каждое с миниатюрой
    for f in stored:
        data = f.read_bytes()
        assert not data.startswith(b"\xff\xd8") and b"PhoneMaker" not in data

    # Клиент получает фото: уменьшено, без EXIF/GPS, без кэширования.
    pid = mine[0]["photos"][0]["id"]
    r = c.get(f"/api/consult-photos/{pid}")
    assert r.status_code == 200 and r.headers["cache-control"] == "private, no-store"
    img = Image.open(io.BytesIO(r.content))
    assert max(img.size) == consult.MAX_SIDE
    assert not img.getexif() and b"PhoneMaker" not in r.content


def test_photo_access_is_restricted(app):
    owner = login(app, "+77010000000", "client123")
    pid = owner.get("/api/me/consultations").json()[0]["photos"][0]["id"]  # демо-заявка к хирургу Ким
    assert owner.get(f"/api/consult-photos/{pid}?thumb=1").status_code == 200
    assert TestClient(app).get(f"/api/consult-photos/{pid}").status_code == 401           # аноним
    stranger = TestClient(app)
    stranger.post("/api/auth/register", json={"name": "Чужой", "phone": "+77079999999", "password": "secret1"})
    assert stranger.get(f"/api/consult-photos/{pid}").status_code == 404                  # другой клиент
    assert login(app, "ahmetova", "surgeon123").get(f"/api/consult-photos/{pid}").status_code == 404  # чужой хирург
    assert login(app, "kim", "surgeon123").get(f"/api/consult-photos/{pid}").status_code == 200
    assert login(app, "admin", "admin123").get(f"/api/consult-photos/{pid}").status_code == 200
    # Фото не раздаются как статика.
    assert TestClient(app).get("/media/marhatovna/consult").status_code == 404


def test_validation(app):
    c = login(app, "+77010000000", "client123")
    base = {"description": DESC, "consent": "true"}
    assert c.post("/api/consultations", data={**base, "consent": "false"}, files=files(jpeg_with_gps())).json()["detail"]["code"] == "consent"
    assert c.post("/api/consultations", data=base, files=files(b"not an image")).json()["detail"]["code"] == "bad_image"
    assert c.post("/api/consultations", data=base, files=files(*[jpeg_with_gps()] * 7)).status_code == 400
    exe = c.post("/api/consultations", data=base, files=[("photos", ("x.jpg", b"MZ\x90\x00" * 100, "image/jpeg"))])
    assert exe.json()["detail"]["code"] == "bad_image"


def test_surgeon_reply_flow(app):
    client = login(app, "+77010000000", "client123")
    r = client.post("/api/consultations", data={"description": DESC, "consent": "true"}, files=files(jpeg_with_gps()))
    cid = r.json()["id"]

    # Не назначена хирургу → видят все хирурги; ответивший становится ведущим.
    s1 = login(app, "seitkali", "surgeon123")
    assert any(x["id"] == cid for x in s1.get("/api/admin/consultations?status=new").json())
    assert s1.get("/api/admin/me").json()["stats"]["consult_new"] >= 1
    assert s1.post(f"/api/admin/consultations/{cid}/reply", json={"text": "Приглашаю на осмотр"}).status_code == 200
    detail = s1.get(f"/api/admin/consultations/{cid}").json()
    assert detail["status"] == "answered" and detail["doctor_id"] is not None
    assert {"view", "reply"} <= {x["action"] for x in detail["log"]}
    assert login(app, "ahmetova", "surgeon123").get(f"/api/admin/consultations/{cid}").status_code == 404

    mine = next(x for x in client.get("/api/me/consultations").json() if x["id"] == cid)
    assert mine["unread"] and mine["messages"][-1]["author"] == "staff"
    client.post(f"/api/me/consultations/{cid}/read")
    assert not next(x for x in client.get("/api/me/consultations").json() if x["id"] == cid)["unread"]
    # Ответ клиента возвращает заявку в «ждёт ответа».
    client.post(f"/api/me/consultations/{cid}/messages", json={"text": "Спасибо! А сколько восстановление?"})
    assert s1.get(f"/api/admin/consultations/{cid}").json()["status"] == "new"


def test_admin_delete_removes_files(app, tmp_path):
    client = login(app, "+77010000000", "client123")
    cid = client.post("/api/consultations", data={"description": DESC, "consent": "true"},
                      files=files(jpeg_with_gps())).json()["id"]
    before = len(list((tmp_path / "private").rglob("*.bin")))
    admin = login(app, "admin", "admin123")
    assert login(app, "kim", "surgeon123").delete(f"/api/admin/consultations/{cid}").status_code == 403
    assert admin.delete(f"/api/admin/consultations/{cid}").status_code == 200
    assert len(list((tmp_path / "private").rglob("*.bin"))) == before - 2
    assert all(x["id"] != cid for x in client.get("/api/me/consultations").json())


def test_open_limit_and_plan(app):
    client = login(app, "+77010000000", "client123")  # одна открытая демо-заявка уже есть
    for _ in range(consult.MAX_OPEN_PER_CLIENT - 1):
        assert client.post("/api/consultations", data={"description": DESC, "consent": "true"},
                           files=files(jpeg_with_gps())).status_code == 200
    r = client.post("/api/consultations", data={"description": DESC, "consent": "true"}, files=files(jpeg_with_gps()))
    assert r.status_code == 429
    app.state.db.run("UPDATE tenants SET plan = 'start'")
    assert client.get("/api/me/consultations").status_code == 403
    assert client.get("/ru/consultation").status_code == 404
