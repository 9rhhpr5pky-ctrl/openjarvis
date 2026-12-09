"""Лист ожидания: пациент ждёт окно у врача, а когда кто-то отменяет запись,
освободившееся время сразу предлагается ожидающим в личном кабинете.

Записывается тот, кто первым нажмёт «Записаться», — остальные предложения
по этому времени гаснут сами (слот уже не свободен).
"""

from __future__ import annotations

from datetime import date, timedelta

from . import booking, notify

SCHEMA = """
CREATE TABLE IF NOT EXISTS waitlist (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id   INTEGER NOT NULL REFERENCES tenants(id),
    client_id   INTEGER NOT NULL REFERENCES users(id),
    doctor_id   INTEGER REFERENCES doctors(id),   -- NULL = любой врач
    service_id  INTEGER REFERENCES services(id),
    date_from   TEXT NOT NULL,
    date_to     TEXT NOT NULL,
    note        TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'active',  -- active | booked | cancelled
    appointment_id INTEGER REFERENCES appointments(id),
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_waitlist ON waitlist(tenant_id, status);

CREATE TABLE IF NOT EXISTS waitlist_offers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    waitlist_id INTEGER NOT NULL REFERENCES waitlist(id) ON DELETE CASCADE,
    doctor_id   INTEGER NOT NULL REFERENCES doctors(id),
    date        TEXT NOT NULL,
    time        TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'offered', -- offered | taken
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (waitlist_id, doctor_id, date, time)
);
"""

MAX_ACTIVE = 3
MAX_DAYS = 120


class WaitlistError(booking.BookingError):
    pass


def ensure_schema(db) -> None:
    db.conn.executescript(SCHEMA)


def _doctor_does(db, doctor_id: int, service_id: int | None) -> bool:
    return service_id is None or bool(
        db.one("SELECT 1 FROM doctor_services WHERE doctor_id = ? AND service_id = ?", doctor_id, service_id))


def add(db, tenant: dict, *, client_id: int, doctor_id: int | None, service_id: int | None,
        date_from: str, date_to: str, note: str = "") -> int:
    today = booking.now_local(tenant).date()
    try:
        d1, d2 = date.fromisoformat(date_from), date.fromisoformat(date_to)
    except (TypeError, ValueError):
        raise WaitlistError("bad_date", "Неверные даты") from None
    d1 = max(d1, today)
    if d2 < d1 or d2 > today + timedelta(days=MAX_DAYS):
        raise WaitlistError("bad_date", "Проверьте период: не в прошлом и не дальше 4 месяцев")
    if doctor_id is not None:
        booking.get_doctor(db, tenant, doctor_id)
        if not _doctor_does(db, doctor_id, service_id):
            raise WaitlistError("bad_service", "Врач не проводит эту услугу")
    n = db.one("SELECT COUNT(*) AS n FROM waitlist WHERE tenant_id = ? AND client_id = ? AND status = 'active'",
               tenant["id"], client_id)["n"]
    if n >= MAX_ACTIVE:
        raise WaitlistError("too_many", "Можно ждать не больше трёх окон одновременно")
    wid = db.run("INSERT INTO waitlist(tenant_id, client_id, doctor_id, service_id, date_from, date_to, note) "
                 "VALUES (?,?,?,?,?,?,?)", tenant["id"], client_id, doctor_id, service_id,
                 d1.isoformat(), d2.isoformat(), (note or "").strip()[:500])
    # Вдруг подходящие окна уже есть — предложим сразу.
    offer_existing(db, tenant, wid)
    return wid


def _is_free(db, tenant: dict, doctor_id: int, day: str, time_: str) -> bool:
    try:
        doctor = booking.get_doctor(db, tenant, doctor_id)
        return any(s["time"] == time_ and s["status"] == booking.FREE for s in booking.day_slots(db, tenant, doctor, day))
    except booking.BookingError:
        return False


def slot_freed(db, tenant: dict, doctor_id: int, day: str, time_: str) -> int:
    """Запись отменили или перенесли: предложить время ожидающим. Возвращает число предложений."""
    if not _is_free(db, tenant, doctor_id, day, time_):
        return 0
    rows = db.all("SELECT * FROM waitlist WHERE tenant_id = ? AND status = 'active' AND date_from <= ? AND date_to >= ? "
                  "AND (doctor_id IS NULL OR doctor_id = ?) ORDER BY id", tenant["id"], day, day, doctor_id)
    n = 0
    for w in rows:
        if not _doctor_does(db, doctor_id, w["service_id"]):
            continue
        if db.one("SELECT 1 FROM waitlist_offers WHERE waitlist_id = ? AND doctor_id = ? AND date = ? AND time = ?",
                  w["id"], doctor_id, day, time_):
            continue
        db.run("INSERT INTO waitlist_offers(waitlist_id, doctor_id, date, time) VALUES (?,?,?,?)",
               w["id"], doctor_id, day, time_)
        n += 1
    if n:
        doc = booking.get_doctor(db, tenant, doctor_id, active_only=False)
        notify.send(tenant, f"🔁 Освободилось окно: {doc['name_ru']}, {day} {time_}. "
                            f"Предложено пациентам из листа ожидания: {n}.")
    return n


def offer_existing(db, tenant: dict, wid: int, limit: int = 6) -> int:
    """Новому ожидающему — уже свободные окна в его периоде (не больше ``limit``)."""
    w = db.one("SELECT * FROM waitlist WHERE id = ?", wid)
    doctors = [w["doctor_id"]] if w["doctor_id"] else [
        r["id"] for r in db.all("SELECT id FROM doctors WHERE tenant_id = ? AND active = 1", tenant["id"])]
    doctors = [d for d in doctors if _doctor_does(db, d, w["service_id"])]
    n, d = 0, date.fromisoformat(w["date_from"])
    end = date.fromisoformat(w["date_to"])
    rules = booking.booking_rules(tenant)
    last_open = booking.now_local(tenant).date() + timedelta(days=rules["days_ahead"])
    while d <= min(end, last_open) and n < limit:
        for did in doctors:
            doc = booking.get_doctor(db, tenant, did)
            for s in booking.day_slots(db, tenant, doc, d.isoformat()):
                if s["status"] == booking.FREE and n < limit:
                    db.run("INSERT OR IGNORE INTO waitlist_offers(waitlist_id, doctor_id, date, time) VALUES (?,?,?,?)",
                           wid, did, d.isoformat(), s["time"])
                    n += 1
        d += timedelta(days=1)
    return n


def offers(db, tenant: dict, wid: int) -> list[dict]:
    """Действующие предложения: время ещё свободно и не прошло."""
    out = []
    for o in db.all("SELECT o.*, d.name_ru AS doctor_ru, d.name_kk AS doctor_kk FROM waitlist_offers o "
                    "JOIN doctors d ON d.id = o.doctor_id WHERE o.waitlist_id = ? AND o.status = 'offered' "
                    "ORDER BY o.date, o.time", wid):
        if _is_free(db, tenant, o["doctor_id"], o["date"], o["time"]):
            out.append(o)
    return out


def accept(db, tenant: dict, offer_id: int, user: dict, lang: str = "ru") -> dict:
    o = db.one("SELECT o.*, w.client_id, w.service_id, w.status AS w_status, w.id AS wid FROM waitlist_offers o "
               "JOIN waitlist w ON w.id = o.waitlist_id WHERE o.id = ? AND w.tenant_id = ?", offer_id, tenant["id"])
    if not o or o["client_id"] != user["id"]:
        raise WaitlistError("not_found", "Предложение не найдено")
    if o["w_status"] != "active" or o["status"] != "offered":
        raise WaitlistError("not_active", "Предложение уже неактуально")
    service_id = o["service_id"] if _doctor_does(db, o["doctor_id"], o["service_id"]) else None
    appt = booking.create_appointment(db, tenant, doctor_id=o["doctor_id"], service_id=service_id, day=o["date"],
                                      time_=o["time"], name=user["name"], phone=user["login"], client_id=user["id"],
                                      source="waitlist", lang=lang, comment="Из листа ожидания")
    db.run("UPDATE waitlist_offers SET status = 'taken' WHERE id = ?", offer_id)
    db.run("UPDATE waitlist SET status = 'booked', appointment_id = ? WHERE id = ?", appt["id"], o["wid"])
    return appt


def expire_old(db, tenant: dict) -> None:
    today = booking.now_local(tenant).date().isoformat()
    db.run("UPDATE waitlist SET status = 'cancelled' WHERE tenant_id = ? AND status = 'active' AND date_to < ?",
           tenant["id"], today)
