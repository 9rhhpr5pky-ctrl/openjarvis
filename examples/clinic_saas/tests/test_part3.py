import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageFilter

from app import consult, notify, reports, summary
from app.auth import RateLimiter
from app.main import create_app
from app.routes import api_public


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("PRIVATE_DIR", str(tmp_path / "private"))
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    api_public.login_limiter = RateLimiter(1000, 60)
    return create_app(str(tmp_path / "t.db"))


def login(app, who, pw):
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"login": who, "password": pw}).status_code == 200
    return c


def jpeg(img):
    b = io.BytesIO(); img.save(b, "JPEG"); return b.getvalue()


def test_photo_quality():
    sharp = Image.effect_noise((1200, 1200), 60).convert("RGB")
    assert consult.quality(jpeg(sharp)) == []
    assert "blurry" in consult.quality(jpeg(sharp.filter(ImageFilter.GaussianBlur(12))))
    assert "dark" in consult.quality(jpeg(Image.new("RGB", (1200, 1200), (15, 15, 15))))
    assert "small" in consult.quality(jpeg(sharp.resize((400, 400))))


def test_photo_check_endpoint(app):
    c = TestClient(app)
    dark = jpeg(Image.new("RGB", (1000, 1000), (10, 10, 10)))
    r = c.post("/api/photo-check", files={"photo": ("a.jpg", dark, "image/jpeg")})
    assert r.status_code == 200 and "dark" in r.json()["issues"]
    assert c.post("/api/photo-check", files={"photo": ("a.jpg", b"nope", "image/jpeg")}).status_code == 400


def test_summary_basic_and_access(app):
    db = app.state.db
    cid = db.one("SELECT c.id FROM consultations c JOIN users u ON u.id = c.client_id WHERE u.login = '+77010000000'")["id"]
    r = login(app, "admin", "admin123").get(f"/api/admin/consultations/{cid}/summary").json()
    assert r["mode"] == "basic"
    assert "Запрос пациента" in r["text"] and "Пациент указал" in r["text"]  # у Айгерим заполнена анкета
    assert "Маммопластика" in r["text"]  # прошлая операция в клинике
    seit = login(app, "seitkali", "surgeon123")
    kim_cid = db.one("SELECT id FROM consultations WHERE doctor_id = (SELECT id FROM doctors WHERE name_ru LIKE 'Ким%')")["id"]
    assert seit.get(f"/api/admin/consultations/{kim_cid}/summary").status_code == 404


class FakeAI:
    def __init__(self):
        self.calls = []
        outer = self

        class Messages:
            def create(self, **kw):
                outer.calls.append(kw)
                class B: type = "text"; text = "Запрос пациента: коррекция век."
                class R: content = [B()]; stop_reason = "end_turn"
                return R()
        self.messages = Messages()


def test_summary_ai_sends_no_photos(app):
    db = app.state.db
    c = consult.get(db, dict(db.one("SELECT * FROM tenants")) | {"settings": {}}, db.one("SELECT id FROM consultations LIMIT 1")["id"])
    ai = FakeAI()
    t = dict(db.one("SELECT * FROM tenants")) | {"settings": {}}
    r = summary.make(db, t, c, ai)
    assert r["mode"] == "ai" and r["text"].startswith("Запрос пациента")
    sent = ai.calls[0]["messages"][0]["content"]
    assert isinstance(sent, str) and "Не ставь диагнозов" in ai.calls[0]["system"]  # только текст, без изображений


def test_reports(app):
    adm = login(app, "admin", "admin123")
    r = adm.get("/api/admin/reports?days=30").json()
    assert r["bookings"] > 0 and {f["key"] for f in r["funnel"]} >= {"consult", "surgeries"}
    assert any(s["rating"] == 9.0 for s in r["surgeons"])  # Сейткали: оценки 8 и 10
    assert login(app, "kim", "surgeon123").get("/api/admin/reports").status_code == 403
    assert adm.post("/api/admin/reports/send").json()["detail"]["code"] == "no_token"


def test_telegram_notifications(app, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    posted = []
    monkeypatch.setattr(notify, "_post", lambda token, chat, text: posted.append(text) or True)
    adm = login(app, "admin", "admin123")
    adm.put("/api/admin/settings", json={"telegram_chat_id": "-100500"})
    assert adm.get("/api/admin/settings").json()["settings"]["telegram_chat_id"] == "-100500"
    assert adm.post("/api/admin/telegram/test").status_code == 200
    assert adm.post("/api/admin/reports/send").status_code == 200
    assert any("отчёт за 7 дн." in p for p in posted)
    t = dict(app.state.db.one("SELECT * FROM tenants"))
    import json
    t["settings"] = json.loads(t["settings"])
    before = len(notify._sent)
    # Новая онлайн-запись → уведомление
    from app import booking
    from datetime import timedelta
    db = app.state.db
    doc = booking.get_doctor(db, t, db.one("SELECT id FROM doctors LIMIT 1")["id"])
    d = booking.now_local(t).date() + timedelta(days=3)
    while not [s for s in booking.day_slots(db, t, doc, d.isoformat()) if s["status"] == "free"]:
        d += timedelta(days=1)
    tm = next(s["time"] for s in booking.day_slots(db, t, doc, d.isoformat()) if s["status"] == "free")
    TestClient(app).post("/api/appointments", json={"doctor_id": doc["id"], "date": d.isoformat(), "time": tm,
                                                    "name": "Тест", "phone": "+77051112233", "consent": True})
    assert any("Новая запись" in x[1] for x in notify._sent[before:])


def test_weekly_due():
    from datetime import datetime
    from unittest import mock
    t = {"settings": {}}
    with mock.patch("app.reports.booking.now_local", return_value=datetime(2026, 12, 7, 9, 30)):  # понедельник
        assert reports.weekly_due(None, t)
        t["settings"]["weekly_report_sent"] = "2026-W50"
        assert not reports.weekly_due(None, t)
    with mock.patch("app.reports.booking.now_local", return_value=datetime(2026, 12, 8, 10, 0)):
        assert not reports.weekly_due({}, {"settings": {}})
