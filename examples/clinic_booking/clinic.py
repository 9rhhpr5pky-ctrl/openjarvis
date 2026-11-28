"""Бизнес-логика онлайн-записи в медицинскую клинику.

Только стандартная библиотека Python: sqlite3 + datetime.
Модуль ничего не знает про HTTP — его можно использовать из бота,
CLI или любого другого интерфейса.
"""

from __future__ import annotations

import re
import sqlite3
import threading
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

SCHEMA = """
CREATE TABLE IF NOT EXISTS doctors (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    specialty    TEXT NOT NULL,
    slot_minutes INTEGER NOT NULL DEFAULT 30,
    work_start   TEXT NOT NULL DEFAULT '09:00',
    work_end     TEXT NOT NULL DEFAULT '18:00',
    work_days    TEXT NOT NULL DEFAULT '1,2,3,4,5',   -- 1=Пн ... 7=Вс
    active       INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS appointments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    doctor_id    INTEGER NOT NULL REFERENCES doctors(id),
    date         TEXT NOT NULL,          -- YYYY-MM-DD
    time         TEXT NOT NULL,          -- HH:MM
    patient_name TEXT NOT NULL,
    phone        TEXT NOT NULL,
    comment      TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'booked',   -- booked | cancelled | done
    created_at   TEXT NOT NULL
);

-- Защита от двойной записи на одно и то же время.
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_slot
    ON appointments(doctor_id, date, time) WHERE status = 'booked';

-- Закрытые дни/часы: doctor_id NULL = вся клиника, time NULL = весь день.
CREATE TABLE IF NOT EXISTS closures (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    doctor_id INTEGER REFERENCES doctors(id),
    date      TEXT NOT NULL,
    time      TEXT,
    reason    TEXT NOT NULL DEFAULT ''
);
"""

DEMO_DOCTORS = [
    ("Иванова Анна Сергеевна", "Терапевт", 30, "09:00", "18:00", "1,2,3,4,5"),
    ("Петров Дмитрий Олегович", "Стоматолог", 60, "10:00", "19:00", "1,2,3,4,5,6"),
    ("Смирнова Елена Викторовна", "Педиатр", 20, "08:00", "14:00", "1,3,5"),
    ("Кузнецов Игорь Павлович", "Кардиолог", 40, "12:00", "20:00", "2,4,6"),
]

# Насколько вперёд можно записаться.
BOOKING_HORIZON_DAYS = 60

PHONE_RE = re.compile(r"^\+?\d{10,15}$")


class BookingError(Exception):
    """Ошибка, которую можно показать пользователю как есть."""


@dataclass
class Slot:
    time: str
    status: str  # free | booked | closed | past

    def as_dict(self) -> dict:
        return {"time": self.time, "status": self.status}


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise BookingError("Неверная дата, ожидается формат ГГГГ-ММ-ДД") from None


def _parse_time(value: str) -> time:
    try:
        return datetime.strptime(value, "%H:%M").time()
    except (TypeError, ValueError):
        raise BookingError("Неверное время, ожидается формат ЧЧ:ММ") from None


def normalize_phone(phone: str) -> str:
    cleaned = re.sub(r"[\s\-()]", "", phone or "")
    if not PHONE_RE.match(cleaned):
        raise BookingError("Укажите телефон: 10–15 цифр, например +79991234567")
    return cleaned


class Clinic:
    def __init__(self, db_path: str = "clinic.db", now=datetime.now):
        self._now = now
        self._lock = threading.Lock()
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        if self.db.execute("SELECT COUNT(*) FROM doctors").fetchone()[0] == 0:
            self.db.executemany(
                "INSERT INTO doctors(name, specialty, slot_minutes, work_start,"
                " work_end, work_days) VALUES (?,?,?,?,?,?)",
                DEMO_DOCTORS,
            )
            self.db.commit()

    # ------------------------------------------------------------------ врачи
    def list_doctors(self, include_inactive: bool = False) -> list[dict]:
        sql = "SELECT * FROM doctors"
        if not include_inactive:
            sql += " WHERE active = 1"
        rows = self.db.execute(sql + " ORDER BY specialty, name").fetchall()
        return [dict(r) for r in rows]

    def get_doctor(self, doctor_id) -> dict:
        row = self.db.execute(
            "SELECT * FROM doctors WHERE id = ?", (doctor_id,)
        ).fetchone()
        if row is None:
            raise BookingError("Врач не найден")
        return dict(row)

    def add_doctor(self, name, specialty, slot_minutes=30, work_start="09:00",
                   work_end="18:00", work_days="1,2,3,4,5") -> dict:
        name, specialty = (name or "").strip(), (specialty or "").strip()
        if not name or not specialty:
            raise BookingError("Укажите ФИО и специальность врача")
        start, end = _parse_time(work_start), _parse_time(work_end)
        if start >= end:
            raise BookingError("Начало приёма должно быть раньше окончания")
        try:
            slot_minutes = int(slot_minutes)
        except (TypeError, ValueError):
            raise BookingError("Длительность приёма должна быть числом") from None
        if not 5 <= slot_minutes <= 240:
            raise BookingError("Длительность приёма: от 5 до 240 минут")
        days = sorted({int(d) for d in str(work_days).split(",") if d.strip()})
        if not days or any(d < 1 or d > 7 for d in days):
            raise BookingError("Рабочие дни: числа 1–7 через запятую")
        cur = self.db.execute(
            "INSERT INTO doctors(name, specialty, slot_minutes, work_start,"
            " work_end, work_days) VALUES (?,?,?,?,?,?)",
            (name, specialty, slot_minutes, work_start, work_end,
             ",".join(map(str, days))),
        )
        self.db.commit()
        return self.get_doctor(cur.lastrowid)

    def set_doctor_active(self, doctor_id, active: bool) -> None:
        self.get_doctor(doctor_id)
        self.db.execute("UPDATE doctors SET active = ? WHERE id = ?",
                        (1 if active else 0, doctor_id))
        self.db.commit()

    # ------------------------------------------------------------ расписание
    def _day_closure(self, doctor_id, day: str):
        return self.db.execute(
            "SELECT reason FROM closures WHERE date = ? AND time IS NULL"
            " AND (doctor_id IS NULL OR doctor_id = ?)",
            (day, doctor_id),
        ).fetchone()

    def day_schedule(self, doctor_id, day_str: str) -> dict:
        """Все слоты врача на дату со статусами free/booked/closed/past."""
        doctor = self.get_doctor(doctor_id)
        day = _parse_date(day_str)
        now = self._now()
        result = {"date": day.isoformat(), "doctor_id": doctor["id"],
                  "day_status": "open", "reason": "", "slots": []}

        if not doctor["active"]:
            return {**result, "day_status": "closed", "reason": "Врач не ведёт приём"}
        if day.isoweekday() not in {int(d) for d in doctor["work_days"].split(",")}:
            return {**result, "day_status": "closed", "reason": "Выходной день врача"}
        if day < now.date():
            return {**result, "day_status": "past", "reason": "Дата уже прошла"}
        if day > now.date() + timedelta(days=BOOKING_HORIZON_DAYS):
            return {**result, "day_status": "closed",
                    "reason": f"Запись открыта на {BOOKING_HORIZON_DAYS} дней вперёд"}
        closure = self._day_closure(doctor["id"], day.isoformat())
        if closure:
            return {**result, "day_status": "closed",
                    "reason": closure["reason"] or "День закрыт для записи"}

        booked = {r["time"] for r in self.db.execute(
            "SELECT time FROM appointments WHERE doctor_id = ? AND date = ?"
            " AND status = 'booked'", (doctor["id"], day.isoformat()))}
        closed = {r["time"] for r in self.db.execute(
            "SELECT time FROM closures WHERE date = ? AND time IS NOT NULL"
            " AND (doctor_id IS NULL OR doctor_id = ?)",
            (day.isoformat(), doctor["id"]))}

        step = timedelta(minutes=doctor["slot_minutes"])
        cur = datetime.combine(day, _parse_time(doctor["work_start"]))
        end = datetime.combine(day, _parse_time(doctor["work_end"]))
        slots = []
        while cur + step <= end:
            t = cur.strftime("%H:%M")
            if t in booked:
                status = "booked"
            elif t in closed:
                status = "closed"
            elif cur <= now:
                status = "past"
            else:
                status = "free"
            slots.append(Slot(t, status).as_dict())
            cur += step

        result["slots"] = slots
        if not any(s["status"] == "free" for s in slots):
            result["day_status"] = "full"
        return result

    def days_overview(self, doctor_id, start_str: str | None = None,
                      days: int = 14) -> list[dict]:
        """Сводка по дням для календаря: open / full / closed / past."""
        start = _parse_date(start_str) if start_str else self._now().date()
        try:
            days = max(1, min(int(days), 62))
        except (TypeError, ValueError):
            raise BookingError("Параметр days должен быть числом") from None
        out = []
        for i in range(days):
            d = (start + timedelta(days=i)).isoformat()
            s = self.day_schedule(doctor_id, d)
            free = sum(1 for x in s["slots"] if x["status"] == "free")
            out.append({"date": d, "status": s["day_status"],
                        "free": free, "reason": s["reason"]})
        return out

    # ----------------------------------------------------------------- запись
    def book(self, doctor_id, day: str, slot_time: str, patient_name: str,
             phone: str, comment: str = "") -> dict:
        patient_name = (patient_name or "").strip()
        if len(patient_name) < 2:
            raise BookingError("Укажите имя пациента")
        phone = normalize_phone(phone)
        comment = (comment or "").strip()[:500]
        _parse_time(slot_time)

        with self._lock:
            schedule = self.day_schedule(doctor_id, day)
            slot = next((s for s in schedule["slots"] if s["time"] == slot_time), None)
            if schedule["day_status"] in ("closed", "past"):
                raise BookingError(f"На эту дату записи нет: {schedule['reason']}")
            if slot is None:
                raise BookingError("Такого времени нет в расписании врача")
            if slot["status"] != "free":
                raise BookingError({
                    "booked": "Это время уже занято, выберите другое",
                    "closed": "Это время закрыто для записи",
                    "past": "Это время уже прошло",
                }[slot["status"]])
            try:
                cur = self.db.execute(
                    "INSERT INTO appointments(doctor_id, date, time, patient_name,"
                    " phone, comment, created_at) VALUES (?,?,?,?,?,?,?)",
                    (int(doctor_id), schedule["date"], slot_time, patient_name,
                     phone, comment, self._now().isoformat(timespec="seconds")),
                )
                self.db.commit()
            except sqlite3.IntegrityError:
                self.db.rollback()
                raise BookingError("Это время уже занято, выберите другое") from None
        return self.get_appointment(cur.lastrowid)

    def get_appointment(self, appt_id) -> dict:
        row = self.db.execute(
            "SELECT a.*, d.name AS doctor_name, d.specialty FROM appointments a"
            " JOIN doctors d ON d.id = a.doctor_id WHERE a.id = ?", (appt_id,)
        ).fetchone()
        if row is None:
            raise BookingError("Запись не найдена")
        return dict(row)

    def cancel_by_patient(self, appt_id, phone: str) -> dict:
        """Пациент отменяет запись, подтверждая её номером телефона."""
        try:
            appt = self.get_appointment(int(appt_id))
        except (TypeError, ValueError):
            raise BookingError("Запись не найдена") from None
        if appt["phone"] != normalize_phone(phone):
            raise BookingError("Запись не найдена")  # не раскрываем чужие записи
        return self._cancel(appt)

    def cancel_by_admin(self, appt_id) -> dict:
        return self._cancel(self.get_appointment(appt_id))

    def _cancel(self, appt: dict) -> dict:
        if appt["status"] != "booked":
            raise BookingError("Запись уже отменена или завершена")
        self.db.execute("UPDATE appointments SET status = 'cancelled' WHERE id = ?",
                        (appt["id"],))
        self.db.commit()
        return self.get_appointment(appt["id"])

    def mark_done(self, appt_id) -> dict:
        appt = self.get_appointment(appt_id)
        if appt["status"] != "booked":
            raise BookingError("Отметить можно только активную запись")
        self.db.execute("UPDATE appointments SET status = 'done' WHERE id = ?",
                        (appt["id"],))
        self.db.commit()
        return self.get_appointment(appt["id"])

    def list_appointments(self, day: str | None = None, doctor_id=None,
                          include_cancelled: bool = False) -> list[dict]:
        sql = ("SELECT a.*, d.name AS doctor_name, d.specialty FROM appointments a"
               " JOIN doctors d ON d.id = a.doctor_id WHERE 1=1")
        args: list = []
        if day:
            sql += " AND a.date = ?"
            args.append(_parse_date(day).isoformat())
        if doctor_id:
            sql += " AND a.doctor_id = ?"
            args.append(int(doctor_id))
        if not include_cancelled:
            sql += " AND a.status != 'cancelled'"
        sql += " ORDER BY a.date, a.time, d.name"
        return [dict(r) for r in self.db.execute(sql, args)]

    # -------------------------------------------------------------- закрытия
    def add_closure(self, day: str, doctor_id=None, slot_time: str | None = None,
                    reason: str = "") -> dict:
        d = _parse_date(day).isoformat()
        if doctor_id:
            self.get_doctor(doctor_id)
        else:
            doctor_id = None
        if slot_time:
            _parse_time(slot_time)
        else:
            slot_time = None
        cur = self.db.execute(
            "INSERT INTO closures(doctor_id, date, time, reason) VALUES (?,?,?,?)",
            (doctor_id, d, slot_time, (reason or "").strip()[:200]),
        )
        self.db.commit()
        # Сколько активных записей попадает под закрытие — админу надо обзвонить.
        sql = "SELECT COUNT(*) FROM appointments WHERE status='booked' AND date = ?"
        args: list = [d]
        if doctor_id:
            sql += " AND doctor_id = ?"
            args.append(doctor_id)
        if slot_time:
            sql += " AND time = ?"
            args.append(slot_time)
        affected = self.db.execute(sql, args).fetchone()[0]
        return {"id": cur.lastrowid, "affected_appointments": affected}

    def list_closures(self) -> list[dict]:
        rows = self.db.execute(
            "SELECT c.*, d.name AS doctor_name FROM closures c"
            " LEFT JOIN doctors d ON d.id = c.doctor_id"
            " WHERE c.date >= ? ORDER BY c.date, c.time",
            (self._now().date().isoformat(),),
        )
        return [dict(r) for r in rows]

    def delete_closure(self, closure_id) -> None:
        cur = self.db.execute("DELETE FROM closures WHERE id = ?", (closure_id,))
        self.db.commit()
        if cur.rowcount == 0:
            raise BookingError("Закрытие не найдено")
