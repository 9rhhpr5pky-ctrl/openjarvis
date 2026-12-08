from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import assistant, booking
from app.auth import RateLimiter
from app.main import create_app
from app.routes import api_assistant, api_public


class Block(SimpleNamespace):
    def to_dict(self):
        return dict(self.__dict__)


def text(t):
    return Block(type="text", text=t)


def tool(name, inp, id_="tu_1"):
    return Block(type="tool_use", id=id_, name=name, input=inp)


class FakeClaude:
    """Играет роль модели: отдаёт заранее заданные ответы и запоминает запросы."""

    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.calls.append({**kw, "messages": [dict(m) for m in kw["messages"]]})
        content, stop = self.script.pop(0)
        return SimpleNamespace(content=content, stop_reason=stop)


@pytest.fixture
def app(tmp_path):
    api_public.booking_limiter = RateLimiter(1000, 60)
    api_assistant.chat_limiter = RateLimiter(1000, 60)
    return create_app(str(tmp_path / "t.db"))


def next_workday(app, doctor_id=1):
    db = app.state.db
    doc = db.one("SELECT * FROM doctors WHERE id = ?", doctor_id)
    t = db.one("SELECT * FROM tenants WHERE id = ?", doc["tenant_id"])
    t["settings"] = {}
    d = booking.now_local(t).date() + timedelta(days=2)
    while d.isoweekday() not in {int(x) for x in doc["work_days"].split(",")}:
        d += timedelta(days=1)
    return d.isoformat()


def say(c, msg, session=None, lang="ru"):
    r = c.post("/api/assistant/chat", json={"message": msg, "session": session, "lang": lang})
    assert r.status_code == 200, r.text
    return r.json()


def test_basic_mode_without_key(app):
    c = TestClient(app)
    assert c.get("/api/assistant/status").json() == {"enabled": True, "mode": "basic"}
    r = say(c, "Сколько стоит блефаропластика?")
    assert "Блефаропластика" in r["reply"] and "350 000" in r["reply"] and r["mode"] == "basic"
    assert "от 650" not in r["reply"]  # «от» только для цены без диапазона
    assert "хирург" in say(c, "У меня болит шов, это нормально?", r["session"])["reply"]
    assert "103" in say(c, "После операции кровотечение", r["session"])["reply"]
    assert "Әл-Фараби" in say(c, "Сіздер қайдасыздар?", lang="kk")["reply"]
    hist = c.get(f"/api/assistant/history?session={r['session']}").json()["messages"]
    assert [m["role"] for m in hist] == ["user", "assistant"] * 3


def test_ai_books_after_confirmation(app):
    date = next_workday(app)
    free = [s["time"] for s in TestClient(app).get(f"/api/slots?doctor_id=1&date={date}").json() if s["status"] == "free"]
    fake = FakeClaude([
        ([tool("find_free_slots", {"doctor_id": 1, "date_from": date, "days": 3})], "tool_use"),
        ([text(f"Есть время {date} в {free[0]}. Как вас зовут и ваш телефон?")], "end_turn"),
        # модель пытается записать без подтверждения — сервер не даёт
        ([tool("create_booking", {"service_id": 2, "doctor_id": 1, "date": date, "time": free[0], "name": "Алия",
                                  "phone": "+77011234567", "comment": "", "client_confirmed": False}, "tu_2")], "tool_use"),
        ([text("Проверьте, пожалуйста: ... Всё верно? Согласны на обработку данных?")], "end_turn"),
        ([tool("create_booking", {"service_id": 2, "doctor_id": 1, "date": date, "time": free[0], "name": "Алия",
                                  "phone": "8 701 123 45 67", "comment": "", "client_confirmed": True}, "tu_3")], "tool_use"),
        ([text("Готово, вы записаны!")], "end_turn"),
    ])
    app.state.ai_client = fake
    c = TestClient(app)
    r1 = say(c, "Хочу на блефаропластику к Ахметовой")
    assert r1["mode"] == "ai" and "Как вас зовут" in r1["reply"]
    r2 = say(c, "Алия, 87011234567", r1["session"])
    assert "Всё верно" in r2["reply"] and "booked" not in r2
    assert fake.calls[3]["messages"][-1]["content"][0]["is_error"] is True  # отказ без подтверждения
    r3 = say(c, "Да, всё верно, согласна", r1["session"])
    assert r3["booked"] and r3["reply"] == "Готово, вы записаны!"
    a = app.state.db.one("SELECT * FROM appointments WHERE source = 'assistant'")
    assert a["phone"] == "+77011234567" and a["date"] == date and a["time"] == free[0] and a["service_id"] == 2
    # слот занят на сайте
    slots = {s["time"]: s["status"] for s in c.get(f"/api/slots?doctor_id=1&date={date}").json()}
    assert slots[free[0]] == "booked"
    # параметры запроса к Claude
    call = fake.calls[0]
    assert call["model"] == "claude-opus-5-5" and call["fallbacks"] == "default"
    assert "thinking" not in call and "tool_choice" not in call
    assert all(t["strict"] for t in call["tools"])
    assert "Данные клиники" in call["system"][1]["text"] and "Ахметова" in call["system"][1]["text"]
    # история хранится на сервере и продолжает диалог
    assert len(fake.calls[4]["messages"]) > len(fake.calls[0]["messages"])


def test_ai_errors_degrade_to_basic(app):
    class Broken:
        beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: (_ for _ in ()).throw(RuntimeError("down"))))
    app.state.ai_client = Broken()
    r = say(TestClient(app), "Где вы находитесь?")
    assert "Аль-Фараби" in r["reply"]


def test_refusal_and_unknown_session(app):
    app.state.ai_client = FakeClaude([([], "refusal")])
    c = TestClient(app)
    r = say(c, "что-то странное", session="подделка")
    assert "позвоните" in r["reply"].lower() and r["session"] != "подделка"
    assert c.get("/api/assistant/history?session=чужая").json() == {"messages": []}


def test_tool_validation(app):
    db = app.state.db
    t = db.one("SELECT * FROM tenants")
    t["settings"] = {}
    s = {"lang": "ru", "booked_ids": []}
    out, err = assistant.run_tool(db, t, "create_booking", {"service_id": 2, "doctor_id": 1, "date": "2020-01-01",
                                  "time": "10:00", "name": "Тест", "phone": "123", "comment": "", "client_confirmed": True}, s)
    assert err and "телефон" in out
    out, err = assistant.run_tool(db, t, "find_free_slots", {"doctor_id": 999, "date_from": "2026-01-01", "days": 3}, s)
    assert err
    out, err = assistant.run_tool(db, t, "drop_tables", {}, s)
    assert err


def test_disabled_on_start_plan(app):
    app.state.db.run("UPDATE tenants SET plan = 'start'")
    c = TestClient(app)
    assert c.post("/api/assistant/chat", json={"message": "привет"}).status_code == 403
    assert "assistant.js" not in c.get("/ru/").text
