"""JSON API для сайта: услуги, врачи, свободные слоты, запись, кабинет клиента."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import booking, video
from ..auth import (RateLimiter, client_ip, create_session, current_user, destroy_session,
                    hash_password, normalize_phone, require_user, set_session_cookie,
                    verify_password, SESSION_COOKIE)
from ..i18n import pick
from ..tenancy import current_tenant

router = APIRouter(prefix="/api")

booking_limiter = RateLimiter(limit=10, window=3600)
login_limiter = RateLimiter(limit=10, window=600)

ERR_STATUS = {"slot_taken": 409, "not_found": 404, "no_doctor": 404, "too_many": 429}


def _err(e: booking.BookingError):
    raise HTTPException(ERR_STATUS.get(e.code, 400), {"code": e.code, "message": str(e)})


def service_public(s: dict, lang: str) -> dict:
    return {"id": s["id"], "category": pick(s, "category", lang), "name": pick(s, "name", lang),
            "description": pick(s, "desc", lang), "price_from": s["price_from"],
            "price_to": s["price_to"], "duration": pick(s, "duration", lang)}


def doctor_public(d: dict, lang: str) -> dict:
    return {"id": d["id"], "name": pick(d, "name", lang), "title": pick(d, "title", lang),
            "bio": pick(d, "bio", lang), "experience": d["experience"], "photo_url": d["photo_url"]}


def list_services(db, tenant: dict) -> list[dict]:
    return db.all("SELECT * FROM services WHERE tenant_id = ? AND active = 1 ORDER BY sort, id", tenant["id"])


def list_doctors(db, tenant: dict, service_id: int | None = None) -> list[dict]:
    if service_id:
        return db.all("SELECT d.* FROM doctors d JOIN doctor_services ds ON ds.doctor_id = d.id "
                      "WHERE d.tenant_id = ? AND d.active = 1 AND ds.service_id = ? ORDER BY d.sort, d.id",
                      tenant["id"], service_id)
    return db.all("SELECT * FROM doctors WHERE tenant_id = ? AND active = 1 ORDER BY sort, id", tenant["id"])


@router.get("/services")
def api_services(request: Request, lang: str = "ru"):
    t = current_tenant(request)
    return [service_public(s, lang) for s in list_services(request.app.state.db, t)]


@router.get("/doctors")
def api_doctors(request: Request, lang: str = "ru", service_id: int | None = None):
    t = current_tenant(request)
    return [doctor_public(d, lang) for d in list_doctors(request.app.state.db, t, service_id)]


@router.get("/availability")
def api_availability(request: Request, doctor_id: int, start: str | None = None, days: int = 14):
    t = current_tenant(request)
    db = request.app.state.db
    try:
        return booking.availability(db, t, booking.get_doctor(db, t, doctor_id), start, days)
    except booking.BookingError as e:
        _err(e)


@router.get("/slots")
def api_slots(request: Request, doctor_id: int, date: str):
    t = current_tenant(request)
    db = request.app.state.db
    try:
        slots = booking.day_slots(db, t, booking.get_doctor(db, t, doctor_id), date)
    except booking.BookingError as e:
        _err(e)
    # Клиенту не важно, почему слот недоступен: прошедшие показываем как закрытые.
    return [{"time": s["time"], "status": "closed" if s["status"] == "past" else s["status"]} for s in slots]


class BookingIn(BaseModel):
    service_id: int | None = None
    doctor_id: int
    date: str
    time: str
    name: str = Field(max_length=100)
    phone: str = Field(max_length=30)
    comment: str = Field("", max_length=1000)
    consent: bool = False
    lang: str = "ru"
    password: str | None = Field(None, max_length=128)  # создать кабинет вместе с записью
    video: bool = False  # консультация по видео (для пациентов из других городов)


@router.post("/appointments")
def api_book(request: Request, response: Response, body: BookingIn):
    t = current_tenant(request)
    db = request.app.state.db
    booking_limiter.check(f"{t['id']}:{client_ip(request)}")
    user = current_user(request, t)
    phone = normalize_phone(body.phone)
    if not phone:
        raise HTTPException(400, {"code": "bad_phone", "message": "Неверный номер телефона"})

    client_id = user["id"] if user and user["role"] == "client" else None
    if client_id is None and body.password:
        if len(body.password) < 6:
            raise HTTPException(400, {"code": "bad_password", "message": "Короткий пароль"})
        if db.one("SELECT 1 FROM users WHERE tenant_id = ? AND login = ?", t["id"], phone):
            raise HTTPException(409, {"code": "exists", "message": "Номер уже зарегистрирован"})
    try:
        appt = booking.create_appointment(
            db, t, doctor_id=body.doctor_id, service_id=body.service_id, day=body.date,
            time_=body.time, name=body.name, phone=phone, comment=body.comment,
            client_id=client_id, lang=body.lang, consent=body.consent)
    except booking.BookingError as e:
        _err(e)
    if client_id is None and body.password:
        uid = db.run("INSERT INTO users(tenant_id, role, login, name, password_hash, lang) "
                     "VALUES (?, 'client', ?, ?, ?, ?)",
                     t["id"], phone, body.name.strip(), hash_password(body.password), body.lang)
        db.run("UPDATE appointments SET client_id = ? WHERE id = ?", uid, appt["id"])
        set_session_cookie(response, create_session(db, uid))
    video_url = video.set_video(db, t, appt["id"], True) if body.video else None
    return {"id": appt["id"], "video_url": video_url, "date": appt["date"], "time": appt["time"],
            "doctor": pick(appt, "doctor_name", body.lang), "service": pick(appt, "service_name", body.lang)}


# --- Кабинет клиента ---------------------------------------------------------

class LoginIn(BaseModel):
    login: str = Field(max_length=60)
    password: str = Field(max_length=128)


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    phone: str = Field(max_length=30)
    password: str = Field(min_length=6, max_length=128)
    lang: str = "ru"


def _user_out(u: dict) -> dict:
    return {"id": u["id"], "name": u["name"], "login": u["login"], "role": u["role"], "doctor_id": u["doctor_id"]}


@router.post("/auth/login")
def api_login(request: Request, response: Response, body: LoginIn):
    t = current_tenant(request)
    db = request.app.state.db
    login_limiter.check(f"{t['id']}:{client_ip(request)}")
    login = normalize_phone(body.login) or body.login.strip().lower()
    u = db.one("SELECT * FROM users WHERE tenant_id = ? AND login = ? AND active = 1", t["id"], login)
    if not u or not verify_password(body.password, u["password_hash"]):
        raise HTTPException(401, {"code": "bad_login", "message": "Неверный логин или пароль"})
    set_session_cookie(response, create_session(db, u["id"]))
    return _user_out(u)


@router.post("/auth/register")
def api_register(request: Request, response: Response, body: RegisterIn):
    t = current_tenant(request)
    db = request.app.state.db
    login_limiter.check(f"{t['id']}:{client_ip(request)}")
    phone = normalize_phone(body.phone)
    if not phone:
        raise HTTPException(400, {"code": "bad_phone", "message": "Неверный номер телефона"})
    if db.one("SELECT 1 FROM users WHERE tenant_id = ? AND login = ?", t["id"], phone):
        raise HTTPException(409, {"code": "exists", "message": "Номер уже зарегистрирован"})
    uid = db.run("INSERT INTO users(tenant_id, role, login, name, password_hash, lang) VALUES (?, 'client', ?, ?, ?, ?)",
                 t["id"], phone, body.name.strip(), hash_password(body.password), body.lang)
    set_session_cookie(response, create_session(db, uid))
    return _user_out(db.one("SELECT * FROM users WHERE id = ?", uid))


@router.post("/auth/logout")
def api_logout(request: Request, response: Response):
    destroy_session(request.app.state.db, request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@router.get("/me")
def api_me(request: Request):
    t = current_tenant(request)
    u = current_user(request, t)
    return _user_out(u) if u else None


@router.get("/me/appointments")
def api_my_appointments(request: Request, lang: str = "ru"):
    t = current_tenant(request)
    u = require_user(request, t, {"client"})
    rows = request.app.state.db.all(
        "SELECT a.*, d.name_ru AS doctor_name_ru, d.name_kk AS doctor_name_kk, "
        "s.name_ru AS service_name_ru, s.name_kk AS service_name_kk FROM appointments a "
        "JOIN doctors d ON d.id = a.doctor_id LEFT JOIN services s ON s.id = a.service_id "
        "WHERE a.tenant_id = ? AND a.client_id = ? ORDER BY a.date DESC, a.time DESC", t["id"], u["id"])
    today = booking.now_local(t).date().isoformat()
    return [{"id": a["id"], "date": a["date"], "time": a["time"], "status": a["status"],
             "doctor": pick(a, "doctor_name", lang), "service": pick(a, "service_name", lang),
             "upcoming": a["date"] >= today and a["status"] == "booked",
             "video_url": video.url(a) if a["date"] >= today and a["status"] == "booked" else None} for a in rows]


@router.post("/me/appointments/{appt_id}/cancel")
def api_cancel(request: Request, appt_id: int):
    t = current_tenant(request)
    u = require_user(request, t, {"client"})
    try:
        booking.cancel_appointment(request.app.state.db, t, appt_id, client_id=u["id"])
    except booking.BookingError as e:
        _err(e)
    return {"ok": True}
