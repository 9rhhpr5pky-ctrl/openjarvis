"""Расписание и запись: свободные/занятые слоты, создание и отмена записей.

Модуль не знает про HTTP — его используют сайт, панель клиники и AI-ассистент.
Время — местное время клиники (по умолчанию Asia/Almaty).
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

FREE, BOOKED, CLOSED, PAST = "free", "booked", "closed", "past"


class BookingError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _t(s: str) -> time:
    return datetime.strptime(s, "%H:%M").time()


def _d(s: str) -> date:
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        raise BookingError("bad_date", "Неверная дата") from None


def booking_rules(tenant: dict) -> dict:
    s = tenant.get("settings", {})
    return {
        "days_ahead": int(s.get("booking_days_ahead", 30)),
        "min_lead_minutes": int(s.get("min_lead_minutes", 120)),
        "max_active_per_phone": int(s.get("max_active_per_phone", 3)),
        "tz": s.get("timezone", "Asia/Almaty"),
    }


def now_local(tenant: dict) -> datetime:
    return datetime.now(ZoneInfo(booking_rules(tenant)["tz"])).replace(tzinfo=None)


def _grid(doctor: dict) -> list[str]:
    """Все слоты рабочего дня врача с учётом перерыва."""
    step = timedelta(minutes=int(doctor["slot_minutes"]))
    cur = datetime.combine(date.min, _t(doctor["work_start"]))
    end = datetime.combine(date.min, _t(doctor["work_end"]))
    bs = _t(doctor["break_start"]) if doctor.get("break_start") else None
    be = _t(doctor["break_end"]) if doctor.get("break_end") else None
    out = []
    while cur + step <= end:
        t = cur.time()
        if not (bs and be and bs <= t < be):
            out.append(t.strftime("%H:%M"))
        cur += step
    return out


def day_slots(db, tenant: dict, doctor: dict, day: str, *, for_staff: bool = False) -> list[dict]:
    """Слоты врача на дату: [{time, status, appointment_id?}].

    Для клиента прошедшие слоты и слоты ближе ``min_lead_minutes`` — ``past``.
    """
    d = _d(day)
    rules = booking_rules(tenant)
    overrides = db.all(
        "SELECT * FROM slot_overrides WHERE tenant_id = ? AND date = ? "
        "AND (doctor_id = ? OR doctor_id IS NULL)", tenant["id"], day, doctor["id"])
    work_days = {int(x) for x in str(doctor["work_days"]).split(",") if x.strip()}
    is_workday = d.isoweekday() in work_days
    day_open = any(o["kind"] == "open" and o["time"] is None for o in overrides)
    day_closed = any(o["kind"] == "closed" and o["time"] is None for o in overrides)

    times = set(_grid(doctor)) if (is_workday or day_open) else set()
    times |= {o["time"] for o in overrides if o["kind"] == "open" and o["time"]}
    closed_times = {o["time"] for o in overrides if o["kind"] == "closed" and o["time"]}

    booked = {a["time"]: a["id"] for a in db.all(
        "SELECT id, time FROM appointments WHERE doctor_id = ? AND date = ? AND status = 'booked'",
        doctor["id"], day)}
    times |= set(booked)  # записи вне сетки (после переноса) тоже показываем

    lead = now_local(tenant) + timedelta(minutes=0 if for_staff else rules["min_lead_minutes"])
    out = []
    for t in sorted(times):
        if t in booked:
            st = BOOKED
        elif day_closed or t in closed_times:
            st = CLOSED
        elif datetime.combine(d, _t(t)) <= lead:
            st = PAST
        else:
            st = FREE
        item = {"time": t, "status": st}
        if for_staff and t in booked:
            item["appointment_id"] = booked[t]
        out.append(item)
    return out


def availability(db, tenant: dict, doctor: dict, start: str | None = None, days: int = 14) -> list[dict]:
    """Сводка по дням для календаря: сколько свободных слотов в каждый день."""
    rules = booking_rules(tenant)
    today = now_local(tenant).date()
    first = max(_d(start), today) if start else today
    last = today + timedelta(days=rules["days_ahead"])
    out = []
    for i in range(min(days, 62)):
        d = first + timedelta(days=i)
        if d > last:
            break
        slots = day_slots(db, tenant, doctor, d.isoformat())
        free = sum(1 for s in slots if s["status"] == FREE)
        status = FREE if free else (CLOSED if not slots or all(s["status"] in (CLOSED, PAST) for s in slots) else BOOKED)
        out.append({"date": d.isoformat(), "free": free, "total": len(slots), "status": status})
    return out


def get_doctor(db, tenant: dict, doctor_id: int, active_only: bool = True) -> dict:
    sql = "SELECT * FROM doctors WHERE id = ? AND tenant_id = ?" + (" AND active = 1" if active_only else "")
    doc = db.one(sql, doctor_id, tenant["id"])
    if not doc:
        raise BookingError("no_doctor", "Врач не найден")
    return doc


def create_appointment(db, tenant: dict, *, doctor_id: int, service_id: int | None, day: str,
                       time_: str, name: str, phone: str, comment: str = "",
                       client_id: int | None = None, source: str = "online", lang: str = "ru",
                       consent: bool = True, for_staff: bool = False) -> dict:
    name = (name or "").strip()
    if not 2 <= len(name) <= 100:
        raise BookingError("bad_name", "Укажите имя")
    if not consent:
        raise BookingError("no_consent", "Нужно согласие на обработку персональных данных")
    doctor = get_doctor(db, tenant, doctor_id)
    if service_id is not None:
        ok = db.one("SELECT 1 FROM services s JOIN doctor_services ds ON ds.service_id = s.id "
                    "WHERE s.id = ? AND s.tenant_id = ? AND ds.doctor_id = ? AND s.active = 1",
                    service_id, tenant["id"], doctor_id)
        if not ok:
            raise BookingError("bad_service", "Врач не проводит эту услугу")

    rules = booking_rules(tenant)
    d = _d(day)
    if not for_staff and d > now_local(tenant).date() + timedelta(days=rules["days_ahead"]):
        raise BookingError("too_far", "На эту дату запись ещё не открыта")
    slot = next((s for s in day_slots(db, tenant, doctor, day, for_staff=for_staff) if s["time"] == time_), None)
    if not slot or slot["status"] != FREE:
        raise BookingError("slot_taken", "Это время уже занято или недоступно")

    if not for_staff:
        active = db.one("SELECT COUNT(*) AS n FROM appointments WHERE tenant_id = ? AND phone = ? "
                        "AND status = 'booked' AND date >= ?",
                        tenant["id"], phone, now_local(tenant).date().isoformat())["n"]
        if active >= rules["max_active_per_phone"]:
            raise BookingError("too_many", "У вас уже есть несколько активных записей")

    try:
        with db.tx():
            appt_id = db.conn.execute(
                "INSERT INTO appointments(tenant_id, doctor_id, service_id, client_id, date, time, name, "
                "phone, comment, source, lang, consent_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,datetime('now'))",
                (tenant["id"], doctor_id, service_id, client_id, day, time_, name, phone,
                 (comment or "")[:1000], source, lang)).lastrowid
    except sqlite3.IntegrityError:
        raise BookingError("slot_taken", "Это время только что заняли, выберите другое") from None
    appt = get_appointment(db, tenant, appt_id)
    if source != "admin":
        from . import notify
        src = {"online": "сайт", "assistant": "AI-ассистент", "waitlist": "лист ожидания"}.get(source, source)
        notify.send(tenant, f"🗓 Новая запись ({src}): {name}, {phone}\n{appt['doctor_name_ru']} — "
                            f"{day} {time_}" + (f"\n{appt['service_name_ru']}" if appt["service_name_ru"] else ""))
    return appt


def get_appointment(db, tenant: dict, appt_id: int) -> dict | None:
    return db.one(
        "SELECT a.*, d.name_ru AS doctor_name_ru, d.name_kk AS doctor_name_kk, "
        "s.name_ru AS service_name_ru, s.name_kk AS service_name_kk "
        "FROM appointments a JOIN doctors d ON d.id = a.doctor_id "
        "LEFT JOIN services s ON s.id = a.service_id WHERE a.id = ? AND a.tenant_id = ?",
        appt_id, tenant["id"])


def cancel_appointment(db, tenant: dict, appt_id: int, *, client_id: int | None = None) -> dict:
    appt = get_appointment(db, tenant, appt_id)
    if not appt or (client_id is not None and appt["client_id"] != client_id):
        raise BookingError("not_found", "Запись не найдена")
    if appt["status"] != "booked":
        raise BookingError("not_active", "Запись уже не активна")
    db.run("UPDATE appointments SET status = 'cancelled', updated_at = datetime('now') WHERE id = ?", appt_id)
    _freed(db, tenant, appt)
    return get_appointment(db, tenant, appt_id)


def _freed(db, tenant: dict, appt: dict) -> None:
    """Слот освободился — предложить его листу ожидания."""
    from . import waitlist
    if appt["date"] >= now_local(tenant).date().isoformat():
        waitlist.slot_freed(db, tenant, appt["doctor_id"], appt["date"], appt["time"])


# --- Операции панели клиники -------------------------------------------------

STATUSES = {"booked", "cancelled", "done", "no_show"}


def set_status(db, tenant: dict, appt_id: int, status: str) -> dict:
    if status not in STATUSES:
        raise BookingError("bad_status", "Неизвестный статус")
    appt = get_appointment(db, tenant, appt_id)
    if not appt:
        raise BookingError("not_found", "Запись не найдена")
    if status == "booked" and appt["status"] != "booked":
        # восстановить можно, только если время ещё свободно
        busy = db.one("SELECT 1 FROM appointments WHERE doctor_id = ? AND date = ? AND time = ? "
                      "AND status = 'booked' AND id != ?", appt["doctor_id"], appt["date"], appt["time"], appt_id)
        if busy:
            raise BookingError("slot_taken", "Это время уже занято другой записью")
    db.run("UPDATE appointments SET status = ?, updated_at = datetime('now') WHERE id = ?", status, appt_id)
    if status == "cancelled" and appt["status"] == "booked":
        _freed(db, tenant, appt)
    return get_appointment(db, tenant, appt_id)


def reschedule(db, tenant: dict, appt_id: int, *, day: str, time_: str, doctor_id: int | None = None) -> dict:
    appt = get_appointment(db, tenant, appt_id)
    if not appt:
        raise BookingError("not_found", "Запись не найдена")
    if appt["status"] != "booked":
        raise BookingError("not_active", "Перенести можно только активную запись")
    doctor = get_doctor(db, tenant, doctor_id or appt["doctor_id"])
    slot = next((s for s in day_slots(db, tenant, doctor, day, for_staff=True) if s["time"] == time_), None)
    if not slot or slot["status"] != FREE:
        raise BookingError("slot_taken", "Это время занято или закрыто")
    try:
        db.run("UPDATE appointments SET doctor_id = ?, date = ?, time = ?, updated_at = datetime('now') WHERE id = ?",
               doctor["id"], day, time_, appt_id)
    except sqlite3.IntegrityError:
        raise BookingError("slot_taken", "Это время только что заняли") from None
    _freed(db, tenant, appt)
    return get_appointment(db, tenant, appt_id)


def change_slot(db, tenant: dict, *, doctor_id: int | None, day: str, time_: str | None,
                action: str, reason: str = "") -> dict:
    """Закрыть / открыть / вернуть по графику слот (time_) или весь день (time_=None).

    doctor_id=None — для всей клиники (праздник, санитарный день).
    """
    _d(day)
    if time_ is not None:
        _t(time_)
    if doctor_id is not None:
        get_doctor(db, tenant, doctor_id, active_only=False)
    if action not in ("close", "open", "reset"):
        raise BookingError("bad_action", "Неизвестное действие")
    if action == "close" and time_ and doctor_id:
        if db.one("SELECT 1 FROM appointments WHERE doctor_id = ? AND date = ? AND time = ? AND status = 'booked'",
                  doctor_id, day, time_):
            raise BookingError("has_booking", "На это время есть запись: сначала перенесите или отмените её")
    with db.tx():
        db.conn.execute("DELETE FROM slot_overrides WHERE tenant_id = ? AND date = ? AND doctor_id IS ? AND time IS ?",
                        (tenant["id"], day, doctor_id, time_))
        if action != "reset":
            db.conn.execute("INSERT INTO slot_overrides(tenant_id, doctor_id, date, time, kind, reason) "
                            "VALUES (?,?,?,?,?,?)",
                            (tenant["id"], doctor_id, day, time_, "closed" if action == "close" else "open",
                             (reason or "")[:200]))
    affected = 0
    if action == "close" and time_ is None:
        sql = "SELECT COUNT(*) AS n FROM appointments WHERE tenant_id = ? AND date = ? AND status = 'booked'"
        args = [tenant["id"], day]
        if doctor_id:
            sql += " AND doctor_id = ?"
            args.append(doctor_id)
        affected = db.one(sql, *args)["n"]
    return {"ok": True, "bookings_on_day": affected}


def day_info(db, tenant: dict, doctor: dict, day: str) -> dict:
    """Состояние дня врача для панели: рабочий ли, закрыт/открыт вручную."""
    d = _d(day)
    ov = db.all("SELECT * FROM slot_overrides WHERE tenant_id = ? AND date = ? AND time IS NULL "
                "AND (doctor_id = ? OR doctor_id IS NULL)", tenant["id"], day, doctor["id"])
    work_days = {int(x) for x in str(doctor["work_days"]).split(",") if x.strip()}
    return {
        "is_workday": d.isoweekday() in work_days,
        "closed": next(({"reason": o["reason"], "clinic": o["doctor_id"] is None} for o in ov if o["kind"] == "closed"), None),
        "opened": any(o["kind"] == "open" for o in ov),
    }
