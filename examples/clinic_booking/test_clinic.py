"""Тесты логики записи: python -m unittest test_clinic.py"""

import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from clinic import BookingError, Clinic
from notify import Notifier, Scheduler, digest_text, reminder_text

# Понедельник, 10:00. Иванова (терапевт): Пн–Пт 09:00–18:00, слот 30 мин,
# перерыв 13:00–14:00. По умолчанию онлайн-запись не позже чем за 60 минут.
NOW = datetime(2026, 12, 7, 10, 0)
MON, TUE, SUN = "2026-12-07", "2026-12-08", "2026-12-13"


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


class ClinicTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(NOW)
        self.c = Clinic(":memory:", now=self.clock)
        self.doc = next(d for d in self.c.list_doctors() if d["specialty"] == "Терапевт")["id"]
        self.events = []
        self.c.on_event = lambda e, a: self.events.append((e, a["id"]))

    def tearDown(self):
        self.c.db.close()

    def book(self, day=TUE, t="11:00", phone="+79991234567", **kw):
        return self.c.book(self.doc, day, t, kw.pop("name", "Иван Петров"), phone,
                           consent=kw.pop("consent", True), **kw)

    def slot(self, day, t, staff=False):
        s = self.c.day_schedule(self.doc, day, staff=staff)
        return next((x["status"] for x in s["slots"] if x["time"] == t), None)

    # ---------------------------------------------------------- расписание
    def test_slots_statuses_and_lead_time(self):
        s = self.c.day_schedule(self.doc, MON)
        self.assertEqual(s["slots"][0], {"time": "09:00", "status": "past"})
        self.assertEqual(self.slot(MON, "10:30"), "closed")   # меньше часа до приёма
        self.assertEqual(self.slot(MON, "10:30", staff=True), "free")
        self.assertEqual(self.slot(MON, "11:00"), "free")
        self.assertEqual(s["slots"][-1]["time"], "17:30")

    def test_break_removes_slots(self):
        times = [x["time"] for x in self.c.day_schedule(self.doc, TUE)["slots"]]
        self.assertIn("12:30", times)
        self.assertNotIn("13:00", times)
        self.assertNotIn("13:30", times)
        self.assertIn("14:00", times)

    def test_break_with_uneven_grid(self):
        d = self.c.add_doctor(dict(name="Тест", specialty="ЛОР", slot_minutes=40,
                                   work_start="09:00", work_end="15:00",
                                   break_start="12:00", break_end="12:30",
                                   work_days="1,2,3,4,5"))
        times = [x["time"] for x in self.c.day_schedule(d["id"], TUE)["slots"]]
        self.assertEqual(times, ["09:00", "09:40", "10:20", "11:00",
                                 "12:30", "13:10", "13:50"])

    def test_weekend_and_horizon(self):
        self.assertEqual(self.c.day_schedule(self.doc, SUN)["day_status"], "closed")
        self.c.update_settings({"booking_horizon_days": 7})
        self.assertEqual(self.c.day_schedule(self.doc, "2026-12-15")["day_status"], "closed")
        self.assertEqual(self.c.day_schedule(self.doc, "2026-12-15", staff=True)["day_status"], "open")

    def test_days_overview(self):
        days = self.c.days_overview(self.doc, MON, 7)
        self.assertEqual([d["status"] for d in days], ["open"] * 5 + ["closed", "closed"])

    # --------------------------------------------------------------- запись
    def test_book_and_no_double_booking(self):
        a = self.book(phone="8 999 123-45-67")
        self.assertEqual(a["phone"], "+79991234567")
        self.assertEqual(a["source"], "online")
        self.assertIsNotNone(a["consent_at"])
        self.assertEqual(self.slot(TUE, "11:00"), "booked")
        with self.assertRaisesRegex(BookingError, "занято"):
            self.book(phone="+79990000000")
        self.assertEqual(self.events, [("booked", a["id"])])

    def test_consent_required_online_only(self):
        with self.assertRaisesRegex(BookingError, "согласие"):
            self.book(consent=False)
        a = self.c.book(self.doc, TUE, "11:00", "По телефону", "+79991234567", source="admin")
        self.assertEqual(a["source"], "admin")

    def test_admin_can_book_inside_lead_time(self):
        with self.assertRaisesRegex(BookingError, "недоступно"):
            self.book(day=MON, t="10:30")
        self.c.book(self.doc, MON, "10:30", "Срочный", "+79991234567", source="admin")

    def test_cannot_book_past_or_offgrid(self):
        with self.assertRaisesRegex(BookingError, "прошло"):
            self.book(day=MON, t="09:30")
        with self.assertRaisesRegex(BookingError, "нет в расписании"):
            self.book(t="11:10")
        with self.assertRaisesRegex(BookingError, "нет в расписании"):
            self.book(t="13:00")  # перерыв

    def test_limit_per_phone(self):
        self.c.update_settings({"max_active_per_phone": 2})
        self.book(t="11:00")
        self.book(t="11:30")
        with self.assertRaisesRegex(BookingError, "активных записей"):
            self.book(t="12:00")
        # Администратор лимитом не ограничен.
        self.c.book(self.doc, TUE, "12:00", "Иван", "+79991234567", source="admin")

    # ------------------------------------------------- статусы и перенос
    def test_cancel_frees_slot_and_checks_phone(self):
        a = self.book()
        with self.assertRaises(BookingError):
            self.c.cancel_by_patient(a["id"], "+70000000000")
        self.c.cancel_by_patient(a["id"], "+7 (999) 123-45-67")
        self.assertEqual(self.slot(TUE, "11:00"), "free")
        self.book(phone="+79990000000")
        self.assertIn(("cancelled_by_patient", a["id"]), self.events)

    def test_status_transitions(self):
        a = self.book()
        with self.assertRaisesRegex(BookingError, "не начался"):
            self.c.set_status(a["id"], "done")
        self.clock.now = datetime(2026, 12, 8, 11, 5)  # приём начался
        self.assertEqual(self.c.set_status(a["id"], "no_show")["status"], "no_show")
        self.assertEqual(self.c.set_status(a["id"], "done")["status"], "done")
        self.assertEqual(self.c.set_status(a["id"], "booked")["status"], "booked")

    def test_restore_conflict(self):
        a = self.book()
        self.c.set_status(a["id"], "cancelled")
        self.book(phone="+79990000000")  # слот освободился и занят другим
        with self.assertRaisesRegex(BookingError, "занято"):
            self.c.set_status(a["id"], "booked")

    def test_reschedule(self):
        a = self.book()
        other = self.book(t="12:00", phone="+79990000000")
        with self.assertRaisesRegex(BookingError, "занято"):
            self.c.reschedule(a["id"], TUE, "12:00")
        moved = self.c.reschedule(a["id"], "2026-12-09", "15:00")
        self.assertEqual((moved["date"], moved["time"]), ("2026-12-09", "15:00"))
        self.assertEqual(self.slot(TUE, "11:00"), "free")
        self.assertEqual(self.slot("2026-12-09", "15:00"), "booked")
        self.assertIn(("rescheduled", a["id"]), self.events)
        self.assertEqual(other["status"], "booked")

    def test_search_history_stats(self):
        a = self.book(name="Сидоров Пётр")
        self.book(t="12:00", name="Иванова Мария", phone="+79990000000")
        self.assertEqual([x["id"] for x in self.c.list_appointments(query="сидоров")], [a["id"]])
        self.assertEqual([x["id"] for x in self.c.list_appointments(query="999 123 45")], [a["id"]])
        self.clock.now = datetime(2026, 12, 8, 12, 0)
        self.c.set_status(a["id"], "done")
        self.assertEqual(len(self.c.patient_history("+79991234567")), 1)
        s = self.c.stats(MON, SUN)
        self.assertEqual((s["total"], s["done"], s["booked"], s["revenue"]), (2, 1, 1, 2000))

    # --------------------------------------------------------- закрытия
    def test_closures(self):
        self.c.add_closure(TUE, slot_time="12:00", reason="Перерыв")
        self.assertEqual(self.slot(TUE, "12:00"), "closed")
        with self.assertRaisesRegex(BookingError, "недоступно"):
            self.book(t="12:00")
        self.book(t="11:00")
        r = self.c.add_closure(TUE, doctor_id=self.doc, reason="Отпуск")
        self.assertEqual(r["affected_appointments"], 1)
        s = self.c.day_schedule(self.doc, TUE)
        self.assertEqual((s["day_status"], s["reason"]), ("closed", "Отпуск"))
        self.c.delete_closure(r["id"])
        self.assertEqual(self.c.day_schedule(self.doc, TUE)["day_status"], "open")

    # ---------------------------------------------- настройки и врачи
    def test_settings_validation(self):
        with self.assertRaises(BookingError):
            self.c.update_settings({"booking_horizon_days": 0})
        with self.assertRaises(BookingError):
            self.c.update_settings({"privacy_url": "javascript:alert(1)"})
        s = self.c.update_settings({"clinic_name": "Клиника Здоровье", "unknown": "x"})
        self.assertEqual(s["clinic_name"], "Клиника Здоровье")
        self.assertNotIn("unknown", s)
        self.assertNotIn("max_active_per_phone", self.c.public_settings())

    def test_doctor_validation_and_update(self):
        with self.assertRaisesRegex(BookingError, "раньше"):
            self.c.add_doctor(dict(name="Врач", specialty="ЛОР", work_start="18:00",
                                   work_end="09:00", work_days="1"))
        with self.assertRaisesRegex(BookingError, "Перерыв"):
            self.c.update_doctor(self.doc, {"break_start": "20:00", "break_end": "21:00"})
        d = self.c.update_doctor(self.doc, {"price": 2500, "break_start": "", "break_end": ""})
        self.assertEqual(d["price"], 2500)
        self.assertIn("13:00", [x["time"] for x in self.c.day_schedule(self.doc, TUE)["slots"]])

    def test_validation(self):
        with self.assertRaisesRegex(BookingError, "телефон"):
            self.book(phone="123")
        with self.assertRaisesRegex(BookingError, "Неверная дата"):
            self.c.day_schedule(self.doc, "07.12.2026")

    # -------------------------------------------------- напоминания
    def test_reminders_and_digest(self):
        a = self.book(day=TUE, t="09:00")   # через 23 часа — пора напомнить
        self.book(day=TUE, t="11:00", phone="+79990000000")  # через 25 часов — рано
        self.assertEqual([x["id"] for x in self.c.due_reminders()], [a["id"]])

        sent = []
        n = Notifier(env={"SMS_WEBHOOK_URL": "https://sms.example/send",
                          "TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "1"},
                     sender=lambda url, payload, headers: sent.append((url, payload)))
        self.clock.now = NOW.replace(hour=19, minute=5)
        Scheduler(self.c, n, now=self.clock).tick()
        import time
        for _ in range(50):
            if len(sent) >= 3:
                break
            time.sleep(0.02)
        sms = [p for u, p in sent if "sms.example" in u]
        tg = [p for u, p in sent if "api.telegram.org" in u]
        self.assertEqual({p["phone"] for p in sms}, {"+79991234567", "+79990000000"})
        self.assertEqual(len(tg), 1)
        self.assertIn("Иван Петров", tg[0]["text"])
        self.assertEqual(self.c.due_reminders(), [])
        # Повторный тик в тот же день — ничего нового.
        Scheduler(self.c, n, now=self.clock).tick()
        time.sleep(0.1)
        self.assertEqual(len(sent), 3)

        cfg = self.c.update_settings({"clinic_address": "ул. Ленина, 1"})
        self.assertIn("ул. Ленина, 1", reminder_text(cfg, a))
        self.assertIn("записей нет", digest_text(self.c, SUN))


class MigrationTest(unittest.TestCase):
    def test_old_database_is_upgraded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "old.db")
            db = sqlite3.connect(path)
            db.executescript("""
                CREATE TABLE doctors (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                    specialty TEXT NOT NULL, slot_minutes INTEGER NOT NULL DEFAULT 30,
                    work_start TEXT NOT NULL DEFAULT '09:00', work_end TEXT NOT NULL DEFAULT '18:00',
                    work_days TEXT NOT NULL DEFAULT '1,2,3,4,5', active INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE appointments (id INTEGER PRIMARY KEY AUTOINCREMENT, doctor_id INTEGER NOT NULL,
                    date TEXT NOT NULL, time TEXT NOT NULL, patient_name TEXT NOT NULL, phone TEXT NOT NULL,
                    comment TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'booked', created_at TEXT NOT NULL);
                INSERT INTO doctors(name, specialty) VALUES ('Старый Врач', 'Терапевт');
                INSERT INTO appointments(doctor_id, date, time, patient_name, phone, created_at)
                    VALUES (1, '2026-12-08', '10:00', 'Пациент', '+79991234567', '2026-12-01');
            """)
            db.commit()
            db.close()
            c = Clinic(path, now=lambda: NOW)
            a = c.get_appointment(1)
            self.assertEqual((a["source"], a["price"]), ("online", 0))
            self.assertEqual(len(c.list_doctors()), 1)  # демо-врачи не добавлены
            self.assertEqual(c.day_schedule(1, TUE)["slots"][2]["status"], "booked")
            c.db.close()


if __name__ == "__main__":
    unittest.main()
