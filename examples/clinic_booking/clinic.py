"""Бизнес-логика онлайн-записи в медицинскую клинику.

Только стандартная библиотека Python: sqlite3 + datetime.
Модуль ничего не знает про HTTP — его можно использовать из бота,
CLI или любого другого интерфейса. О событиях (новая запись, отмена,
перенос) он сообщает через колбэк ``Clinic.on_event``.
"""

from __future__ import annotations

import re
import sqlite3
import threading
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
    status       TEXT NOT NULL DEFAULT 'booked',   -- booked | cancelled | done | no_show
    created_at   TEXT NOT NULL
);

-- Закрытые дни/часы: doctor_id NULL = вся клиника, time NULL = весь день.
CREATE TABLE IF NOT EXISTS closures (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    doctor_id INTEGER REFERENCES doctors(id),
    date      TEXT NOT NULL,
    time      TEXT,
    reason    TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# Колонки, добавленные после первой версии: база старой версии
# обновляется автоматически при запуске.
MIGRATIONS = [
    ("doctors", "description", "TEXT NOT NULL DEFAULT ''"),
    ("doctors", "price", "INTEGER NOT NULL DEFAULT 0"),
    ("doctors", "break_start", "TEXT NOT NULL DEFAULT ''"),
    ("doctors", "break_end", "TEXT NOT NULL DEFAULT ''"),
    ("appointments", "source", "TEXT NOT NULL DEFAULT 'online'"),  # online | admin
    ("appointments", "consent_at", "TEXT"),
    ("appointments", "reminded_at", "TEXT"),
    ("appointments", "updated_at", "TEXT"),
]

INDEXES = """
-- Защита от двойной записи на одно и то же время.
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_slot
    ON appointments(doctor_id, date, time) WHERE status = 'booked';
CREATE INDEX IF NOT EXISTS ix_appt_date ON appointments(date);
CREATE INDEX IF NOT EXISTS ix_appt_phone ON appointments(phone);
"""

DEMO_DOCTORS = [
    dict(name="Иванова Анна Сергеевна", specialty="Терапевт", price=2000,
         slot_minutes=30, work_start="09:00", work_end="18:00",
         break_start="13:00", break_end="14:00", work_days="1,2,3,4,5",
         description="Первичный приём, справки, направления на анализы"),
    dict(name="Петров Дмитрий Олегович", specialty="Стоматолог", price=3500,
         slot_minutes=60, work_start="10:00", work_end="19:00",
         break_start="14:00", break_end="15:00", work_days="1,2,3,4,5,6",
         description="Лечение кариеса, профессиональная гигиена"),
    dict(name="Смирнова Елена Викторовна", specialty="Педиатр", price=2200,
         slot_minutes=20, work_start="08:00", work_end="14:00",
         work_days="1,3,5", description="Приём детей от 0 до 18 лет"),
    dict(name="Кузнецов Игорь Павлович", specialty="Кардиолог", price=3000,
         slot_minutes=40, work_start="12:00", work_end="20:00",
         work_days="2,4,6", description="Консультация, расшифровка ЭКГ"),
]

# Настройки клиники; меняются в панели администратора.
DEFAULT_SETTINGS = {
    "clinic_name": "Медицинская клиника",
    "clinic_address": "",
    "clinic_phone": "",
    "privacy_url": "",           # ссылка на политику обработки ПДн
    "booking_horizon_days": "60",  # насколько вперёд открыта запись
    "min_lead_minutes": "60",      # минимум до приёма для онлайн-записи
    "max_active_per_phone": "3",   # анти-спам: активных записей на один телефон
    "reminder_hours": "24",        # за сколько часов напоминать пациенту
    "digest_hour": "19",           # во сколько слать персоналу список на завтра
}
INT_SETTINGS = {
    "booking_horizon_days": (1, 365),
    "min_lead_minutes": (0, 7 * 24 * 60),
    "max_active_per_phone": (1, 50),
    "reminder_hours": (0, 168),
    "digest_hour": (0, 23),
}
PUBLIC_SETTINGS = ("clinic_name", "clinic_address", "clinic_phone",
                   "privacy_url", "booking_horizon_days")

STATUSES = ("booked", "cancelled", "done", "no_show")
PHONE_RE = re.compile(r"^\+?\d{10,15}$")


class BookingError(Exception):
    """Ошибка, которую можно показать пользователю как есть."""


def _parse_date(value) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise BookingError("Неверная дата, ожидается формат ГГГГ-ММ-ДД") from None


def _parse_time(value) -> time:
    try:
        return datetime.strptime(value, "%H:%M").time()
    except (TypeError, ValueError):
        raise BookingError("Неверное время, ожидается формат ЧЧ:ММ") from None


def _int(value, what: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise BookingError(f"{what}: нужно целое число") from None


def normalize_phone(phone) -> str:
    cleaned = re.sub(r"[\s\-()]", "", str(phone or ""))
    if re.fullmatch(r"8\d{10}", cleaned):  # 8 999 ... → +7 999 ...
        cleaned = "+7" + cleaned[1:]
    if not PHONE_RE.match(cleaned):
        raise BookingError("Укажите телефон: 10–15 цифр, например +79991234567")
    return cleaned


def appt_datetime(appt: dict) -> datetime:
    return datetime.combine(date.fromisoformat(appt["date"]),
                            datetime.strptime(appt["time"], "%H:%M").time())


class Clinic:
    def __init__(self, db_path: str = "clinic.db", now=datetime.now,
                 seed_demo: bool = True):
        self._now = now
        self._lock = threading.RLock()
        self.on_event = None  # callable(event: str, appt: dict) | None
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        if db_path != ":memory:":
            self.db.execute("PRAGMA journal_mode = WAL")
        self.db.executescript(SCHEMA)
        self._migrate()
        self.db.executescript(INDEXES)
        for k, v in DEFAULT_SETTINGS.items():
            self.db.execute("INSERT OR IGNORE INTO settings VALUES (?, ?)", (k, v))
        self.db.commit()
        empty = self.db.execute("SELECT COUNT(*) FROM doctors").fetchone()[0] == 0
        if seed_demo and empty:
            for d in DEMO_DOCTORS:
                self.add_doctor(d)

    def _migrate(self) -> None:
        for table, column, ddl in MIGRATIONS:
            cols = {r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")}
            if column not in cols:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    def _emit(self, event: str, appt: dict) -> None:
        if self.on_event:
            try:
                self.on_event(event, appt)
            except Exception as e:  # noqa: BLE001 — уведомления не ломают запись
                print("Ошибка уведомления:", repr(e))

    # -------------------------------------------------------------- настройки
    def settings(self) -> dict:
        out = {r["key"]: r["value"] for r in self.db.execute("SELECT * FROM settings")}
        for k in INT_SETTINGS:
            out[k] = int(out[k])
        return out

    def public_settings(self) -> dict:
        s = self.settings()
        return {k: s[k] for k in PUBLIC_SETTINGS}

    def update_settings(self, data: dict) -> dict:
        updates = {}
        for k, v in data.items():
            if k not in DEFAULT_SETTINGS:
                continue
            if k in INT_SETTINGS:
                lo, hi = INT_SETTINGS[k]
                n = _int(v, k)
                if not lo <= n <= hi:
                    raise BookingError(f"Значение «{k}» должно быть от {lo} до {hi}")
                updates[k] = str(n)
            else:
                v = str(v or "").strip()[:300]
                if k == "clinic_name" and not v:
                    raise BookingError("Укажите название клиники")
                if k == "privacy_url" and v and not v.startswith(("https://", "http://")):
                    raise BookingError("Ссылка на политику должна начинаться с https://")
                updates[k] = v
        with self._lock:
            self.db.executemany("UPDATE settings SET value = ? WHERE key = ?",
                                [(v, k) for k, v in updates.items()])
            self.db.commit()
        return self.settings()

    def set_internal(self, key: str, value: str) -> None:
        """Служебные значения (например, дата последней рассылки)."""
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))
            self.db.commit()

    def get_internal(self, key: str, default: str = "") -> str:
        row = self.db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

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

    @staticmethod
    def _validate_doctor(d: dict) -> dict:
        name = str(d.get("name") or "").strip()[:120]
        specialty = str(d.get("specialty") or "").strip()[:80]
        if not name or not specialty:
            raise BookingError("Укажите ФИО и специальность врача")
        start = _parse_time(d.get("work_start") or "09:00")
        end = _parse_time(d.get("work_end") or "18:00")
        if start >= end:
            raise BookingError("Начало приёма должно быть раньше окончания")
        slot = _int(d.get("slot_minutes", 30), "Длительность приёма")
        if not 5 <= slot <= 240:
            raise BookingError("Длительность приёма: от 5 до 240 минут")
        price = _int(d.get("price") or 0, "Стоимость")
        if price < 0:
            raise BookingError("Стоимость не может быть отрицательной")
        bs, be = (d.get("break_start") or ""), (d.get("break_end") or "")
        if bool(bs) != bool(be):
            raise BookingError("Перерыв: укажите и начало, и конец (или оставьте оба пустыми)")
        if bs:
            if not start <= _parse_time(bs) < _parse_time(be) <= end:
                raise BookingError("Перерыв должен быть внутри рабочего времени")
        try:
            days = sorted({int(x) for x in str(d.get("work_days") or "").split(",") if x.strip()})
        except ValueError:
            days = []
        if not days or any(x < 1 or x > 7 for x in days):
            raise BookingError("Рабочие дни: числа 1–7 через запятую")
        return dict(name=name, specialty=specialty, slot_minutes=slot,
                    work_start=start.strftime("%H:%M"), work_end=end.strftime("%H:%M"),
                    break_start=bs, break_end=be, work_days=",".join(map(str, days)),
                    price=price, description=str(d.get("description") or "").strip()[:300])

    def add_doctor(self, data: dict) -> dict:
        v = self._validate_doctor(data)
        with self._lock:
            cur = self.db.execute(
                f"INSERT INTO doctors({', '.join(v)}) VALUES ({', '.join('?' * len(v))})",
                list(v.values()))
            self.db.commit()
        return self.get_doctor(cur.lastrowid)

    def update_doctor(self, doctor_id, data: dict) -> dict:
        current = self.get_doctor(doctor_id)
        v = self._validate_doctor({**current, **data})
        with self._lock:
            self.db.execute(
                f"UPDATE doctors SET {', '.join(k + ' = ?' for k in v)} WHERE id = ?",
                [*v.values(), current["id"]])
            self.db.commit()
        return self.get_doctor(current["id"])

    def set_doctor_active(self, doctor_id, active: bool) -> None:
        self.get_doctor(doctor_id)
        with self._lock:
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

    def day_schedule(self, doctor_id, day_str, staff: bool = False) -> dict:
        """Все слоты врача на дату со статусами free / booked / closed / past.

        Для пациентов (staff=False) действуют горизонт записи и минимальное
        время до приёма; администратор (staff=True) может записывать без них.
        """
        doctor = self.get_doctor(doctor_id)
        day = _parse_date(day_str)
        now = self._now()
        cfg = self.settings()
        result = {"date": day.isoformat(), "doctor_id": doctor["id"],
                  "day_status": "open", "reason": "", "slots": []}

        def closed(reason, status="closed"):
            return {**result, "day_status": status, "reason": reason}

        if not doctor["active"]:
            return closed("Врач не ведёт приём")
        if day.isoweekday() not in {int(d) for d in doctor["work_days"].split(",")}:
            return closed("Выходной день врача")
        if day < now.date():
            return closed("Дата уже прошла", "past")
        horizon = cfg["booking_horizon_days"]
        if not staff and day > now.date() + timedelta(days=horizon):
            return closed(f"Запись открыта на {horizon} дней вперёд")
        closure = self._day_closure(doctor["id"], day.isoformat())
        if closure:
            return closed(closure["reason"] or "День закрыт для записи")

        booked = {r["time"] for r in self.db.execute(
            "SELECT time FROM appointments WHERE doctor_id = ? AND date = ?"
            " AND status = 'booked'", (doctor["id"], day.isoformat()))}
        closed_times = {r["time"] for r in self.db.execute(
            "SELECT time FROM closures WHERE date = ? AND time IS NOT NULL"
            " AND (doctor_id IS NULL OR doctor_id = ?)",
            (day.isoformat(), doctor["id"]))}

        lead = timedelta(minutes=0 if staff else cfg["min_lead_minutes"])
        step = timedelta(minutes=doctor["slot_minutes"])
        cur = datetime.combine(day, _parse_time(doctor["work_start"]))
        end = datetime.combine(day, _parse_time(doctor["work_end"]))
        brk = None
        if doctor["break_start"] and doctor["break_end"]:
            brk = (datetime.combine(day, _parse_time(doctor["break_start"])),
                   datetime.combine(day, _parse_time(doctor["break_end"])))
        slots = []
        while cur + step <= end:
            if brk and cur < brk[1] and cur + step > brk[0]:
                cur = brk[1]  # слот задевает перерыв — сетка продолжается после него
                continue
            t = cur.strftime("%H:%M")
            if t in booked:
                status = "booked"
            elif cur <= now:
                status = "past"
            elif t in closed_times or cur < now + lead:
                status = "closed"
            else:
                status = "free"
            slots.append({"time": t, "status": status})
            cur += step

        result["slots"] = slots
        if brk:
            result["break"] = f"{doctor['break_start']}–{doctor['break_end']}"
        if not any(s["status"] == "free" for s in slots):
            result["day_status"] = "full"
        return result

    def days_overview(self, doctor_id, start_str=None, days=14) -> list[dict]:
        """Сводка по дням для календаря: open / full / closed / past."""
        start = _parse_date(start_str) if start_str else self._now().date()
        days = max(1, min(_int(days, "Параметр days"), 62))
        out = []
        for i in range(days):
            d = (start + timedelta(days=i)).isoformat()
            s = self.day_schedule(doctor_id, d)
            free = sum(1 for x in s["slots"] if x["status"] == "free")
            out.append({"date": d, "status": s["day_status"],
                        "free": free, "reason": s["reason"]})
        return out

    def _check_slot(self, doctor_id, day, slot_time, staff: bool) -> dict:
        _parse_time(slot_time)
        schedule = self.day_schedule(doctor_id, day, staff=staff)
        if schedule["day_status"] in ("closed", "past"):
            raise BookingError(f"На эту дату записи нет: {schedule['reason']}")
        slot = next((s for s in schedule["slots"] if s["time"] == slot_time), None)
        if slot is None:
            raise BookingError("Такого времени нет в расписании врача")
        if slot["status"] != "free":
            raise BookingError({
                "booked": "Это время уже занято, выберите другое",
                "closed": "Это время недоступно для записи",
                "past": "Это время уже прошло",
            }[slot["status"]])
        return schedule

    # ----------------------------------------------------------------- запись
    def book(self, doctor_id, day, slot_time, patient_name, phone,
             comment: str = "", consent: bool = False, source: str = "online") -> dict:
        """Создать запись. source='online' — пациент сам, 'admin' — администратор."""
        staff = source == "admin"
        patient_name = str(patient_name or "").strip()[:120]
        if len(patient_name) < 2:
            raise BookingError("Укажите имя пациента")
        phone = normalize_phone(phone)
        comment = str(comment or "").strip()[:500]
        if not staff and not consent:
            raise BookingError("Нужно согласие на обработку персональных данных")

        with self._lock:
            schedule = self._check_slot(doctor_id, day, slot_time, staff)
            if not staff:
                limit = self.settings()["max_active_per_phone"]
                active = self.db.execute(
                    "SELECT COUNT(*) FROM appointments WHERE phone = ? AND status = 'booked'"
                    " AND date >= ?", (phone, self._now().date().isoformat())).fetchone()[0]
                if active >= limit:
                    raise BookingError(
                        f"На этот номер уже {active} активных записей. "
                        "Отмените лишние или позвоните в клинику.")
            now = self._now().isoformat(timespec="seconds")
            try:
                cur = self.db.execute(
                    "INSERT INTO appointments(doctor_id, date, time, patient_name,"
                    " phone, comment, created_at, updated_at, source, consent_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (int(doctor_id), schedule["date"], slot_time, patient_name,
                     phone, comment, now, now, source, now if consent else None),
                )
                self.db.commit()
            except sqlite3.IntegrityError:
                self.db.rollback()
                raise BookingError("Это время уже занято, выберите другое") from None
        appt = self.get_appointment(cur.lastrowid)
        self._emit("booked", appt)
        return appt

    def get_appointment(self, appt_id) -> dict:
        row = self.db.execute(
            "SELECT a.*, d.name AS doctor_name, d.specialty, d.price FROM appointments a"
            " JOIN doctors d ON d.id = a.doctor_id WHERE a.id = ?", (appt_id,)
        ).fetchone()
        if row is None:
            raise BookingError("Запись не найдена")
        return dict(row)

    def _set_status(self, appt_id, status: str, allowed_from=("booked",)) -> dict:
        with self._lock:
            appt = self.get_appointment(appt_id)
            if appt["status"] not in allowed_from:
                raise BookingError("Нельзя изменить статус этой записи")
            self.db.execute(
                "UPDATE appointments SET status = ?, updated_at = ? WHERE id = ?",
                (status, self._now().isoformat(timespec="seconds"), appt["id"]))
            self.db.commit()
        return self.get_appointment(appt["id"])

    def cancel_by_patient(self, appt_id, phone) -> dict:
        """Пациент отменяет запись, подтверждая её номером телефона."""
        try:
            appt = self.get_appointment(int(appt_id))
        except (TypeError, ValueError):
            raise BookingError("Запись не найдена") from None
        if appt["phone"] != normalize_phone(phone):
            raise BookingError("Запись не найдена")  # не раскрываем чужие записи
        if appt["status"] != "booked":
            raise BookingError("Запись уже отменена или завершена")
        if appt_datetime(appt) <= self._now():
            raise BookingError("Время приёма уже прошло")
        appt = self._set_status(appt["id"], "cancelled")
        self._emit("cancelled_by_patient", appt)
        return appt

    def set_status(self, appt_id, status: str) -> dict:
        """Администратор: принят / не пришёл / отменён / вернуть в «записан»."""
        if status not in STATUSES:
            raise BookingError("Неизвестный статус")
        if status == "booked":
            # Вернуть ошибочно отмеченную запись можно, только если слот не занят.
            appt = self.get_appointment(appt_id)
            try:
                return self._set_status(appt_id, "booked",
                                        allowed_from=("done", "no_show", "cancelled"))
            except sqlite3.IntegrityError:
                self.db.rollback()
                raise BookingError(
                    f"Время {appt['time']} уже занято другой записью") from None
        if status in ("done", "no_show") and appt_datetime(self.get_appointment(appt_id)) > self._now():
            raise BookingError("Приём ещё не начался — отметить «принят» или «не пришёл» пока нельзя")
        allowed = ("booked",) if status == "cancelled" else ("booked", "done", "no_show")
        appt = self._set_status(appt_id, status, allowed_from=allowed)
        if status == "cancelled":
            self._emit("cancelled_by_admin", appt)
        return appt

    def reschedule(self, appt_id, new_date, new_time, staff: bool = True) -> dict:
        with self._lock:
            appt = self.get_appointment(appt_id)
            if appt["status"] != "booked":
                raise BookingError("Перенести можно только активную запись")
            schedule = self._check_slot(appt["doctor_id"], new_date, new_time, staff)
            old = {"old_date": appt["date"], "old_time": appt["time"]}
            try:
                self.db.execute(
                    "UPDATE appointments SET date = ?, time = ?, reminded_at = NULL,"
                    " updated_at = ? WHERE id = ?",
                    (schedule["date"], new_time,
                     self._now().isoformat(timespec="seconds"), appt["id"]))
                self.db.commit()
            except sqlite3.IntegrityError:
                self.db.rollback()
                raise BookingError("Это время уже занято, выберите другое") from None
        appt = self.get_appointment(appt["id"])
        self._emit("rescheduled", {**appt, **old})
        return appt

    def list_appointments(self, day=None, doctor_id=None, include_cancelled=False,
                          query: str = "", date_to=None) -> list[dict]:
        sql = ("SELECT a.*, d.name AS doctor_name, d.specialty, d.price"
               " FROM appointments a JOIN doctors d ON d.id = a.doctor_id WHERE 1=1")
        args: list = []
        if day and date_to:
            sql += " AND a.date BETWEEN ? AND ?"
            args += [_parse_date(day).isoformat(), _parse_date(date_to).isoformat()]
        elif day:
            sql += " AND a.date = ?"
            args.append(_parse_date(day).isoformat())
        if doctor_id:
            sql += " AND a.doctor_id = ?"
            args.append(_int(doctor_id, "doctor_id"))
        if not include_cancelled:
            sql += " AND a.status != 'cancelled'"
        query = (query or "").strip()
        digits = re.sub(r"\D", "", query)
        if len(digits) >= 4:  # поиск по телефону
            sql += " AND a.phone LIKE ?"
            args.append(f"%{digits[-10:]}%")
        sql += " ORDER BY a.date, a.time, d.name"
        rows = [dict(r) for r in self.db.execute(sql, args)]
        if query and len(digits) < 4:
            # Поиск по имени в Python: LOWER() в SQLite не понимает кириллицу.
            q = query.lower()
            rows = [r for r in rows if q in r["patient_name"].lower()]
        return rows

    def patient_history(self, phone) -> list[dict]:
        phone = normalize_phone(phone)
        return [dict(r) for r in self.db.execute(
            "SELECT a.*, d.name AS doctor_name, d.specialty, d.price FROM appointments a"
            " JOIN doctors d ON d.id = a.doctor_id WHERE a.phone = ?"
            " ORDER BY a.date DESC, a.time DESC", (phone,))]

    def stats(self, date_from, date_to) -> dict:
        rows = self.list_appointments(date_from, include_cancelled=True, date_to=date_to)
        by = {s: 0 for s in STATUSES}
        for r in rows:
            by[r["status"]] += 1
        revenue = sum(r["price"] for r in rows if r["status"] == "done")
        online = sum(1 for r in rows if r["source"] == "online")
        return {"total": len(rows), **by, "revenue": revenue, "online": online,
                "admin": len(rows) - online}

    # -------------------------------------------------------- напоминания
    def due_reminders(self) -> list[dict]:
        """Активные записи, по которым пора отправить напоминание пациенту."""
        hours = self.settings()["reminder_hours"]
        if hours <= 0:
            return []
        now = self._now()
        rows = self.db.execute(
            "SELECT a.*, d.name AS doctor_name, d.specialty, d.price FROM appointments a"
            " JOIN doctors d ON d.id = a.doctor_id WHERE a.status = 'booked'"
            " AND a.reminded_at IS NULL AND a.date BETWEEN ? AND ?",
            (now.date().isoformat(),
             (now + timedelta(hours=hours)).date().isoformat()))
        return [dict(r) for r in rows
                if now < appt_datetime(dict(r)) <= now + timedelta(hours=hours)]

    def mark_reminded(self, appt_id) -> None:
        with self._lock:
            self.db.execute("UPDATE appointments SET reminded_at = ? WHERE id = ?",
                            (self._now().isoformat(timespec="seconds"), appt_id))
            self.db.commit()

    # -------------------------------------------------------------- закрытия
    def add_closure(self, day, doctor_id=None, slot_time=None, reason: str = "") -> dict:
        d = _parse_date(day).isoformat()
        if doctor_id:
            self.get_doctor(doctor_id)
        else:
            doctor_id = None
        if slot_time:
            _parse_time(slot_time)
        else:
            slot_time = None
        with self._lock:
            cur = self.db.execute(
                "INSERT INTO closures(doctor_id, date, time, reason) VALUES (?,?,?,?)",
                (doctor_id, d, slot_time, str(reason or "").strip()[:200]),
            )
            self.db.commit()
        # Активные записи, попавшие под закрытие, — администратору надо обзвонить.
        affected = [a for a in self.list_appointments(d, doctor_id)
                    if a["status"] == "booked" and (not slot_time or a["time"] == slot_time)]
        return {"id": cur.lastrowid, "affected_appointments": len(affected),
                "affected": affected}

    def list_closures(self) -> list[dict]:
        rows = self.db.execute(
            "SELECT c.*, d.name AS doctor_name FROM closures c"
            " LEFT JOIN doctors d ON d.id = c.doctor_id"
            " WHERE c.date >= ? ORDER BY c.date, c.time",
            (self._now().date().isoformat(),),
        )
        return [dict(r) for r in rows]

    def delete_closure(self, closure_id) -> None:
        with self._lock:
            cur = self.db.execute("DELETE FROM closures WHERE id = ?", (closure_id,))
            self.db.commit()
        if cur.rowcount == 0:
            raise BookingError("Закрытие не найдено")
