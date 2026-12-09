"""API панели клиники: расписание, записи, клиенты, услуги, врачи, сотрудники, настройки.

Роли:
- admin   — всё в своей клинике;
- surgeon — только своё расписание, свои записи и свои пациенты.
"""

from __future__ import annotations

import json
import os
import secrets
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from .. import booking, notify, video
from ..auth import hash_password, normalize_phone, require_user
from ..i18n import pick
from ..plans import PLANS, limit, plan_of
from ..tenancy import current_tenant

router = APIRouter(prefix="/api/admin")

STAFF = {"admin", "surgeon"}
ERR_STATUS = {"slot_taken": 409, "has_booking": 409, "not_found": 404, "no_doctor": 404}


def _err(e: booking.BookingError):
    raise HTTPException(ERR_STATUS.get(e.code, 400), {"code": e.code, "message": str(e)})


def staff(request: Request, admin_only: bool = False) -> tuple[dict, dict]:
    t = current_tenant(request)
    u = require_user(request, t, {"admin"} if admin_only else STAFF)
    return t, u


def own_doctor(u: dict, doctor_id: int | None) -> int | None:
    """Хирург работает только со своим врачом; админ — с любым."""
    if u["role"] == "surgeon":
        if not u["doctor_id"]:
            raise HTTPException(403, {"code": "no_doctor", "message": "Учётная запись не привязана к врачу"})
        if doctor_id not in (None, u["doctor_id"]):
            raise HTTPException(403, {"code": "forbidden", "message": "Доступно только своё расписание"})
        return u["doctor_id"]
    return doctor_id


def check_appt_access(db, t: dict, u: dict, appt_id: int) -> dict:
    appt = booking.get_appointment(db, t, appt_id)
    if not appt:
        raise HTTPException(404, {"code": "not_found", "message": "Запись не найдена"})
    if u["role"] == "surgeon" and appt["doctor_id"] != u["doctor_id"]:
        raise HTTPException(403, {"code": "forbidden", "message": "Это запись другого врача"})
    return appt


def appt_out(a: dict, lang: str = "ru") -> dict:
    return {"id": a["id"], "doctor_id": a["doctor_id"], "service_id": a["service_id"], "date": a["date"],
            "time": a["time"], "name": a["name"], "phone": a["phone"], "comment": a["comment"],
            "staff_note": a.get("staff_note", ""), "status": a["status"], "source": a["source"],
            "lang": a["lang"], "has_account": a["client_id"] is not None, "created_at": a["created_at"],
            "doctor": pick(a, "doctor_name", lang), "service": pick(a, "service_name", lang),
            "video_url": video.url(a)}


# --- Профиль и сводка ----------------------------------------------------------

@router.get("/me")
def me(request: Request):
    t, u = staff(request)
    db = request.app.state.db
    today = booking.now_local(t).date()
    where, args = "tenant_id = ? AND status = 'booked'", [t["id"]]
    if u["role"] == "surgeon":
        where += " AND doctor_id = ?"
        args.append(u["doctor_id"])
    count = lambda extra, *a: db.one(f"SELECT COUNT(*) AS n FROM appointments WHERE {where} {extra}", *args, *a)["n"]
    plan = plan_of(t)
    return {
        "user": {"id": u["id"], "name": u["name"], "login": u["login"], "role": u["role"], "doctor_id": u["doctor_id"]},
        "clinic": {"name": t["name"], "slug": t["slug"], "plan": t["plan"], "plan_name": plan["name_ru"],
                   "features": sorted(plan["features"]), "today": today.isoformat()},
        "stats": {"today": count("AND date = ?", today.isoformat()),
                  "week": count("AND date >= ? AND date < ?", today.isoformat(), (today + timedelta(days=7)).isoformat()),
                  "new_online": count("AND source = 'online' AND created_at >= datetime('now', '-1 day')"),
                  "consult_new": db.one("SELECT COUNT(*) AS n FROM consultations WHERE tenant_id = ? AND status = 'new'"
                                        + (" AND (doctor_id IS NULL OR doctor_id = ?)" if u["role"] == "surgeon" else ""),
                                        t["id"], *([u["doctor_id"]] if u["role"] == "surgeon" else []))["n"],
                  "recovery_alerts": db.one("SELECT COUNT(*) AS n FROM recovery_checkins c JOIN recoveries r ON r.id = c.recovery_id "
                                            "WHERE r.tenant_id = ? AND r.status = 'active' AND c.alert = 1 AND c.alert_seen = 0"
                                            + (" AND r.doctor_id = ?" if u["role"] == "surgeon" else ""),
                                            t["id"], *([u["doctor_id"]] if u["role"] == "surgeon" else []))["n"]},
    }


# --- Расписание ------------------------------------------------------------------

@router.get("/schedule")
def schedule(request: Request, date: str, doctor_id: int | None = None, lang: str = "ru"):
    t, u = staff(request)
    db = request.app.state.db
    doctor_id = own_doctor(u, doctor_id)
    docs = db.all("SELECT * FROM doctors WHERE tenant_id = ? AND active = 1" + (" AND id = ?" if doctor_id else "")
                  + " ORDER BY sort, id", t["id"], *([doctor_id] if doctor_id else []))
    appts = {a["id"]: a for a in db.all(
        "SELECT a.*, s.name_ru AS service_name_ru, s.name_kk AS service_name_kk FROM appointments a "
        "LEFT JOIN services s ON s.id = a.service_id WHERE a.tenant_id = ? AND a.date = ?", t["id"], date)}
    closed_reason = {(o["doctor_id"], o["time"]): o["reason"] for o in db.all(
        "SELECT * FROM slot_overrides WHERE tenant_id = ? AND date = ? AND kind = 'closed'", t["id"], date)}
    extra = {(o["doctor_id"], o["time"]) for o in db.all(
        "SELECT * FROM slot_overrides WHERE tenant_id = ? AND date = ? AND kind = 'open' AND time IS NOT NULL",
        t["id"], date)}
    out = []
    try:
        for d in docs:
            slots = []
            for s in booking.day_slots(db, t, d, date, for_staff=True):
                item = {"time": s["time"], "status": s["status"], "extra": (d["id"], s["time"]) in extra}
                if s.get("appointment_id"):
                    item["appointment"] = appt_out(appts[s["appointment_id"]], lang)
                if s["status"] == "closed":
                    item["reason"] = closed_reason.get((d["id"], s["time"])) or closed_reason.get((None, s["time"]), "")
                slots.append(item)
            out.append({"doctor": {"id": d["id"], "name": pick(d, "name", lang), "work_start": d["work_start"],
                                   "work_end": d["work_end"], "slot_minutes": d["slot_minutes"]},
                        "day": booking.day_info(db, t, d, date), "slots": slots})
    except booking.BookingError as e:
        _err(e)
    # отменённые записи дня — чтобы администратор видел историю
    cancelled = [appt_out(a, lang) for a in appts.values()
                 if a["status"] != "booked" and (not doctor_id or a["doctor_id"] == doctor_id)]
    return {"date": date, "doctors": out, "other": sorted(cancelled, key=lambda a: a["time"])}


class SlotIn(BaseModel):
    doctor_id: int | None = None   # None = вся клиника (только админ)
    date: str
    time: str | None = None        # None = весь день
    action: str                    # close | open | reset
    reason: str = Field("", max_length=200)


@router.post("/slots")
def slots(request: Request, body: SlotIn):
    t, u = staff(request)
    if body.doctor_id is None and u["role"] != "admin":
        raise HTTPException(403, {"code": "forbidden", "message": "Закрыть всю клинику может только администратор"})
    doctor_id = own_doctor(u, body.doctor_id) if body.doctor_id is not None else None
    try:
        return booking.change_slot(request.app.state.db, t, doctor_id=doctor_id, day=body.date,
                                   time_=body.time, action=body.action, reason=body.reason)
    except booking.BookingError as e:
        _err(e)


# --- Записи ----------------------------------------------------------------------

class StaffBookingIn(BaseModel):
    doctor_id: int
    service_id: int | None = None
    date: str
    time: str
    name: str = Field(max_length=100)
    phone: str = Field(max_length=30)
    comment: str = Field("", max_length=1000)


@router.post("/appointments")
def create(request: Request, body: StaffBookingIn):
    """Запись по телефону / на ресепшене."""
    t, u = staff(request)
    db = request.app.state.db
    doctor_id = own_doctor(u, body.doctor_id)
    phone = normalize_phone(body.phone)
    if not phone:
        raise HTTPException(400, {"code": "bad_phone", "message": "Неверный номер телефона"})
    client = db.one("SELECT id FROM users WHERE tenant_id = ? AND login = ? AND role = 'client'", t["id"], phone)
    try:
        a = booking.create_appointment(db, t, doctor_id=doctor_id, service_id=body.service_id, day=body.date,
                                       time_=body.time, name=body.name, phone=phone, comment=body.comment,
                                       client_id=client["id"] if client else None, source="admin",
                                       for_staff=True)
    except booking.BookingError as e:
        _err(e)
    return appt_out(a)


class StatusIn(BaseModel):
    status: str


@router.post("/appointments/{appt_id}/status")
def status(request: Request, appt_id: int, body: StatusIn):
    t, u = staff(request)
    db = request.app.state.db
    check_appt_access(db, t, u, appt_id)
    try:
        return appt_out(booking.set_status(db, t, appt_id, body.status))
    except booking.BookingError as e:
        _err(e)


class RescheduleIn(BaseModel):
    date: str
    time: str
    doctor_id: int | None = None


@router.post("/appointments/{appt_id}/reschedule")
def move(request: Request, appt_id: int, body: RescheduleIn):
    t, u = staff(request)
    db = request.app.state.db
    check_appt_access(db, t, u, appt_id)
    doctor_id = own_doctor(u, body.doctor_id) if body.doctor_id else None
    try:
        return appt_out(booking.reschedule(db, t, appt_id, day=body.date, time_=body.time, doctor_id=doctor_id))
    except booking.BookingError as e:
        _err(e)


class NoteIn(BaseModel):
    staff_note: str = Field("", max_length=2000)


@router.post("/appointments/{appt_id}/note")
def note(request: Request, appt_id: int, body: NoteIn):
    t, u = staff(request)
    db = request.app.state.db
    check_appt_access(db, t, u, appt_id)
    db.run("UPDATE appointments SET staff_note = ?, updated_at = datetime('now') WHERE id = ?", body.staff_note, appt_id)
    return {"ok": True}


@router.get("/free-slots")
def free_slots(request: Request, doctor_id: int, date: str):
    """Свободное время врача — для переноса записи."""
    t, u = staff(request)
    db = request.app.state.db
    doctor_id = own_doctor(u, doctor_id)
    try:
        doc = booking.get_doctor(db, t, doctor_id)
        return [s["time"] for s in booking.day_slots(db, t, doc, date, for_staff=True) if s["status"] == "free"]
    except booking.BookingError as e:
        _err(e)


# --- Клиенты ---------------------------------------------------------------------

@router.get("/clients")
def clients(request: Request, q: str = "", lang: str = "ru"):
    t, u = staff(request)
    db = request.app.state.db
    where, args = "a.tenant_id = ?", [t["id"]]
    if u["role"] == "surgeon":
        where += " AND a.doctor_id = ?"
        args.append(u["doctor_id"])
    q = q.strip()
    if q:
        digits = "".join(ch for ch in q if ch.isdigit())
        where += " AND (a.name LIKE ? " + ("OR a.phone LIKE ?" if digits else "") + ")"
        args.append(f"%{q}%")
        if digits:
            args.append(f"%{digits[-10:]}%")
    today = booking.now_local(t).date().isoformat()
    rows = db.all(
        f"SELECT a.phone, "
        f"  (SELECT name FROM appointments x WHERE x.tenant_id = a.tenant_id AND x.phone = a.phone "
        f"   ORDER BY x.created_at DESC LIMIT 1) AS name, "
        f"  COUNT(*) AS total, "
        f"  SUM(a.status = 'done') AS done, SUM(a.status = 'no_show') AS no_show, "
        f"  SUM(a.status = 'cancelled') AS cancelled, "
        f"  MAX(CASE WHEN a.date < ? THEN a.date END) AS last_visit, "
        f"  MIN(CASE WHEN a.date >= ? AND a.status = 'booked' THEN a.date END) AS next_visit, "
        f"  MAX(a.client_id IS NOT NULL) AS has_account "
        f"FROM appointments a WHERE {where} GROUP BY a.phone "
        f"ORDER BY COALESCE(next_visit, '9999'), last_visit DESC LIMIT 300", today, today, *args)
    return rows


@router.get("/clients/history")
def client_history(request: Request, phone: str, lang: str = "ru"):
    t, u = staff(request)
    db = request.app.state.db
    phone = normalize_phone(phone) or phone
    sql = ("SELECT a.*, d.name_ru AS doctor_name_ru, d.name_kk AS doctor_name_kk, s.name_ru AS service_name_ru, "
           "s.name_kk AS service_name_kk FROM appointments a JOIN doctors d ON d.id = a.doctor_id "
           "LEFT JOIN services s ON s.id = a.service_id WHERE a.tenant_id = ? AND a.phone = ?")
    args = [t["id"], phone]
    if u["role"] == "surgeon":
        sql += " AND a.doctor_id = ?"
        args.append(u["doctor_id"])
    rows = db.all(sql + " ORDER BY a.date DESC, a.time DESC", *args)
    if not rows:
        raise HTTPException(404, {"code": "not_found", "message": "Клиент не найден"})
    account = db.one("SELECT name, created_at FROM users WHERE tenant_id = ? AND login = ? AND role = 'client'",
                     t["id"], phone)
    return {"phone": phone, "name": rows[0]["name"], "account": account,
            "appointments": [appt_out(r, lang) for r in rows]}


# --- Услуги ----------------------------------------------------------------------

class ServiceIn(BaseModel):
    category_ru: str = Field("", max_length=80)
    category_kk: str = Field("", max_length=80)
    name_ru: str = Field(min_length=2, max_length=150)
    name_kk: str = Field("", max_length=150)
    desc_ru: str = Field("", max_length=1000)
    desc_kk: str = Field("", max_length=1000)
    price_from: int = Field(0, ge=0, le=100_000_000)
    price_to: int = Field(0, ge=0, le=100_000_000)
    duration_ru: str = Field("", max_length=60)
    duration_kk: str = Field("", max_length=60)
    sort: int = 0
    active: bool = True
    doctor_ids: list[int] = []


SERVICE_FIELDS = ["category_ru", "category_kk", "name_ru", "name_kk", "desc_ru", "desc_kk", "price_from",
                  "price_to", "duration_ru", "duration_kk", "sort", "active"]


def _set_links(db, t: dict, *, service_id: int | None = None, doctor_id: int | None = None, ids: list[int]):
    """Связи врач–услуга, только в пределах своей клиники."""
    if service_id is not None:
        valid = {r["id"] for r in db.all("SELECT id FROM doctors WHERE tenant_id = ?", t["id"])}
        db.conn.execute("DELETE FROM doctor_services WHERE service_id = ?", (service_id,))
        for did in set(ids) & valid:
            db.conn.execute("INSERT INTO doctor_services VALUES (?,?)", (did, service_id))
    else:
        valid = {r["id"] for r in db.all("SELECT id FROM services WHERE tenant_id = ?", t["id"])}
        db.conn.execute("DELETE FROM doctor_services WHERE doctor_id = ?", (doctor_id,))
        for sid in set(ids) & valid:
            db.conn.execute("INSERT INTO doctor_services VALUES (?,?)", (doctor_id, sid))


@router.get("/services")
def services(request: Request):
    t, _ = staff(request)
    db = request.app.state.db
    rows = db.all("SELECT * FROM services WHERE tenant_id = ? ORDER BY active DESC, sort, id", t["id"])
    links = db.all("SELECT ds.* FROM doctor_services ds JOIN services s ON s.id = ds.service_id WHERE s.tenant_id = ?",
                   t["id"])
    for r in rows:
        r["doctor_ids"] = [l["doctor_id"] for l in links if l["service_id"] == r["id"]]
        r["active"] = bool(r["active"])
    return rows


@router.post("/services")
def service_create(request: Request, body: ServiceIn):
    t, _ = staff(request, admin_only=True)
    db = request.app.state.db
    data = body.model_dump()
    with db.tx():
        sid = db.conn.execute(
            f"INSERT INTO services(tenant_id, {', '.join(SERVICE_FIELDS)}) VALUES (?{', ?' * len(SERVICE_FIELDS)})",
            (t["id"], *[data[f] for f in SERVICE_FIELDS])).lastrowid
        _set_links(db, t, service_id=sid, ids=body.doctor_ids)
    return {"id": sid}


@router.put("/services/{sid}")
def service_update(request: Request, sid: int, body: ServiceIn):
    t, _ = staff(request, admin_only=True)
    db = request.app.state.db
    if not db.one("SELECT 1 FROM services WHERE id = ? AND tenant_id = ?", sid, t["id"]):
        raise HTTPException(404, {"code": "not_found", "message": "Услуга не найдена"})
    data = body.model_dump()
    with db.tx():
        db.conn.execute(f"UPDATE services SET {', '.join(f + ' = ?' for f in SERVICE_FIELDS)} WHERE id = ?",
                        (*[data[f] for f in SERVICE_FIELDS], sid))
        _set_links(db, t, service_id=sid, ids=body.doctor_ids)
    return {"id": sid}


# --- Врачи -----------------------------------------------------------------------

class DoctorIn(BaseModel):
    name_ru: str = Field(min_length=3, max_length=120)
    name_kk: str = Field("", max_length=120)
    title_ru: str = Field("", max_length=150)
    title_kk: str = Field("", max_length=150)
    bio_ru: str = Field("", max_length=2000)
    bio_kk: str = Field("", max_length=2000)
    experience: int = Field(0, ge=0, le=70)
    slot_minutes: int = Field(30, ge=10, le=240)
    work_start: str = Field("10:00", pattern=r"^\d{2}:\d{2}$")
    work_end: str = Field("18:00", pattern=r"^\d{2}:\d{2}$")
    break_start: str = Field("", pattern=r"^(\d{2}:\d{2})?$")
    break_end: str = Field("", pattern=r"^(\d{2}:\d{2})?$")
    work_days: str = Field("1,2,3,4,5", pattern=r"^[1-7](,[1-7])*$|^$")
    sort: int = 0
    active: bool = True
    service_ids: list[int] = []


DOCTOR_FIELDS = ["name_ru", "name_kk", "title_ru", "title_kk", "bio_ru", "bio_kk", "experience", "slot_minutes",
                 "work_start", "work_end", "break_start", "break_end", "work_days", "sort", "active"]


def _check_hours(body: DoctorIn):
    if body.work_start >= body.work_end:
        raise HTTPException(400, {"code": "bad_hours", "message": "Начало приёма должно быть раньше конца"})
    if bool(body.break_start) != bool(body.break_end) or (body.break_start and body.break_start >= body.break_end):
        raise HTTPException(400, {"code": "bad_break", "message": "Проверьте время перерыва"})


@router.get("/doctors")
def doctors(request: Request):
    t, _ = staff(request)
    db = request.app.state.db
    rows = db.all("SELECT * FROM doctors WHERE tenant_id = ? ORDER BY active DESC, sort, id", t["id"])
    links = db.all("SELECT ds.* FROM doctor_services ds JOIN doctors d ON d.id = ds.doctor_id WHERE d.tenant_id = ?",
                   t["id"])
    for r in rows:
        r["service_ids"] = [l["service_id"] for l in links if l["doctor_id"] == r["id"]]
        r["active"] = bool(r["active"])
    return rows


@router.post("/doctors")
def doctor_create(request: Request, body: DoctorIn):
    t, _ = staff(request, admin_only=True)
    db = request.app.state.db
    _check_hours(body)
    lim = limit(t, "doctors")
    n = db.one("SELECT COUNT(*) AS n FROM doctors WHERE tenant_id = ? AND active = 1", t["id"])["n"]
    if lim is not None and body.active and n >= lim:
        raise HTTPException(402, {"code": "plan_limit",
                                  "message": f"Тариф «{plan_of(t)['name_ru']}» позволяет до {lim} врачей"})
    data = body.model_dump()
    with db.tx():
        did = db.conn.execute(
            f"INSERT INTO doctors(tenant_id, {', '.join(DOCTOR_FIELDS)}) VALUES (?{', ?' * len(DOCTOR_FIELDS)})",
            (t["id"], *[data[f] for f in DOCTOR_FIELDS])).lastrowid
        _set_links(db, t, doctor_id=did, ids=body.service_ids)
    return {"id": did}


@router.put("/doctors/{did}")
def doctor_update(request: Request, did: int, body: DoctorIn):
    t, _ = staff(request, admin_only=True)
    db = request.app.state.db
    _check_hours(body)
    cur = db.one("SELECT * FROM doctors WHERE id = ? AND tenant_id = ?", did, t["id"])
    if not cur:
        raise HTTPException(404, {"code": "not_found", "message": "Врач не найден"})
    lim = limit(t, "doctors")
    if lim is not None and body.active and not cur["active"]:
        n = db.one("SELECT COUNT(*) AS n FROM doctors WHERE tenant_id = ? AND active = 1", t["id"])["n"]
        if n >= lim:
            raise HTTPException(402, {"code": "plan_limit", "message": f"Тариф позволяет до {lim} врачей"})
    data = body.model_dump()
    with db.tx():
        db.conn.execute(f"UPDATE doctors SET {', '.join(f + ' = ?' for f in DOCTOR_FIELDS)} WHERE id = ?",
                        (*[data[f] for f in DOCTOR_FIELDS], did))
        _set_links(db, t, doctor_id=did, ids=body.service_ids)
    return {"id": did}


IMAGE_TYPES = {b"\xff\xd8\xff": ".jpg", b"\x89PNG": ".png", b"RIFF": ".webp"}
MAX_PHOTO = 5 * 1024 * 1024


def media_dir() -> Path:
    return Path(os.environ.get("MEDIA_DIR", Path(__file__).resolve().parents[2] / "data" / "media"))


@router.post("/doctors/{did}/photo")
async def doctor_photo(request: Request, did: int, file: UploadFile = File(...)):
    """Фото врача — публичное (показывается на сайте)."""
    t, _ = staff(request, admin_only=True)
    db = request.app.state.db
    if not db.one("SELECT 1 FROM doctors WHERE id = ? AND tenant_id = ?", did, t["id"]):
        raise HTTPException(404, {"code": "not_found", "message": "Врач не найден"})
    data = await file.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        raise HTTPException(413, {"code": "too_big", "message": "Фото больше 5 МБ"})
    ext = next((e for magic, e in IMAGE_TYPES.items() if data.startswith(magic)), None)
    if not ext or (ext == ".webp" and data[8:12] != b"WEBP"):
        raise HTTPException(400, {"code": "bad_image", "message": "Нужно изображение JPG, PNG или WebP"})
    folder = media_dir() / t["slug"] / "doctors"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{did}-{secrets.token_hex(6)}{ext}"
    (folder / name).write_bytes(data)
    url = f"/media/{t['slug']}/doctors/{name}"
    db.run("UPDATE doctors SET photo_url = ? WHERE id = ?", url, did)
    return {"photo_url": url}


# --- Сотрудники ------------------------------------------------------------------

class StaffIn(BaseModel):
    login: str = Field(min_length=3, max_length=40, pattern=r"^[a-zA-Z0-9_.-]+$")
    name: str = Field(min_length=2, max_length=100)
    role: str = Field(pattern=r"^(admin|surgeon)$")
    doctor_id: int | None = None
    password: str | None = Field(None, min_length=6, max_length=128)
    active: bool = True


@router.get("/users")
def users(request: Request):
    t, _ = staff(request, admin_only=True)
    return request.app.state.db.all(
        "SELECT id, login, name, role, doctor_id, active, created_at FROM users "
        "WHERE tenant_id = ? AND role IN ('admin', 'surgeon') ORDER BY role, name", t["id"])


def _check_staff(db, t: dict, body: StaffIn):
    if body.role == "surgeon":
        if not body.doctor_id or not db.one("SELECT 1 FROM doctors WHERE id = ? AND tenant_id = ?",
                                            body.doctor_id, t["id"]):
            raise HTTPException(400, {"code": "need_doctor", "message": "Хирургу нужно выбрать врача"})


@router.post("/users")
def user_create(request: Request, body: StaffIn):
    t, _ = staff(request, admin_only=True)
    db = request.app.state.db
    _check_staff(db, t, body)
    if not body.password:
        raise HTTPException(400, {"code": "need_password", "message": "Укажите пароль"})
    lim = limit(t, "staff_users")
    n = db.one("SELECT COUNT(*) AS n FROM users WHERE tenant_id = ? AND role IN ('admin','surgeon') AND active = 1",
               t["id"])["n"]
    if lim is not None and n >= lim:
        raise HTTPException(402, {"code": "plan_limit", "message": f"Тариф позволяет до {lim} сотрудников"})
    login = body.login.lower()
    if db.one("SELECT 1 FROM users WHERE tenant_id = ? AND login = ?", t["id"], login):
        raise HTTPException(409, {"code": "exists", "message": "Такой логин уже есть"})
    uid = db.run("INSERT INTO users(tenant_id, role, login, name, password_hash, doctor_id, active) "
                 "VALUES (?,?,?,?,?,?,?)", t["id"], body.role, login, body.name, hash_password(body.password),
                 body.doctor_id if body.role == "surgeon" else None, int(body.active))
    return {"id": uid}


@router.put("/users/{uid}")
def user_update(request: Request, uid: int, body: StaffIn):
    t, me_ = staff(request, admin_only=True)
    db = request.app.state.db
    cur = db.one("SELECT * FROM users WHERE id = ? AND tenant_id = ? AND role IN ('admin','surgeon')", uid, t["id"])
    if not cur:
        raise HTTPException(404, {"code": "not_found", "message": "Сотрудник не найден"})
    _check_staff(db, t, body)
    if uid == me_["id"] and (not body.active or body.role != "admin"):
        raise HTTPException(400, {"code": "self", "message": "Нельзя отключить или понизить самого себя"})
    login = body.login.lower()
    if db.one("SELECT 1 FROM users WHERE tenant_id = ? AND login = ? AND id != ?", t["id"], login, uid):
        raise HTTPException(409, {"code": "exists", "message": "Такой логин уже есть"})
    db.run("UPDATE users SET login = ?, name = ?, role = ?, doctor_id = ?, active = ? WHERE id = ?",
           login, body.name, body.role, body.doctor_id if body.role == "surgeon" else None, int(body.active), uid)
    if body.password:
        db.run("UPDATE users SET password_hash = ? WHERE id = ?", hash_password(body.password), uid)
    if not body.active or body.password:
        db.run("DELETE FROM sessions WHERE user_id = ?", uid)  # выкинуть со всех устройств
    return {"id": uid}


# --- Настройки клиники -----------------------------------------------------------

SETTING_KEYS = {
    "brand_ru": 80, "brand_kk": 80, "tagline_ru": 150, "tagline_kk": 150, "hero_ru": 200, "hero_kk": 200,
    "about_ru": 2000, "about_kk": 2000, "address_ru": 200, "address_kk": 200, "hours_ru": 120, "hours_kk": 120,
    "phone": 40, "whatsapp": 20, "instagram": 60, "email": 100, "map_query": 200,
    "telegram_chat_id": 40,
}
NUMERIC_KEYS = {"booking_days_ahead": (1, 365), "min_lead_minutes": (0, 7 * 24 * 60), "max_active_per_phone": (1, 20)}


@router.get("/settings")
def get_settings(request: Request):
    t, _ = staff(request, admin_only=True)
    s = t["settings"]
    return {"settings": {k: s.get(k, "") for k in SETTING_KEYS} | {k: s.get(k, 0) for k in NUMERIC_KEYS},
            "telegram_token": bool(notify.bot_token()),
            "plan": t["plan"],
            "plans": [{"code": c, "name": p["name_ru"], "price_kzt": p["price_kzt"], "features": sorted(p["features"]),
                       "limits": p["limits"]} for c, p in PLANS.items()]}


@router.put("/settings")
async def put_settings(request: Request):
    t, _ = staff(request, admin_only=True)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "bad body")
    s = dict(t["settings"])
    for k, maxlen in SETTING_KEYS.items():
        if k in body:
            s[k] = str(body[k] or "").strip()[:maxlen]
    for k, (lo, hi) in NUMERIC_KEYS.items():
        if k in body:
            try:
                s[k] = max(lo, min(hi, int(body[k])))
            except (TypeError, ValueError):
                raise HTTPException(400, {"code": "bad_number", "message": f"Неверное число: {k}"}) from None
    name = s.get("brand_ru") or t["name"]
    request.app.state.db.run("UPDATE tenants SET settings = ?, name = ? WHERE id = ?",
                             json.dumps(s, ensure_ascii=False), name, t["id"])
    return {"ok": True}
