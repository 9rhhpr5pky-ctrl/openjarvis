"""Тесты логики записи: python -m unittest test_clinic.py"""

import unittest
from datetime import datetime

from clinic import BookingError, Clinic

# Понедельник, 10:00. Иванова (терапевт, id=1): Пн–Пт 09:00–18:00, слот 30 мин.
NOW = datetime(2026, 12, 7, 10, 0)
MON, TUE, SUN = "2026-12-07", "2026-12-08", "2026-12-13"


class ClinicTest(unittest.TestCase):
    def setUp(self):
        self.c = Clinic(":memory:", now=lambda: NOW)
        self.doc = next(d for d in self.c.list_doctors() if d["specialty"] == "Терапевт")["id"]

    def tearDown(self):
        self.c.db.close()

    def slot(self, day, t):
        s = self.c.day_schedule(self.doc, day)
        return next(x["status"] for x in s["slots"] if x["time"] == t)

    def test_slots_statuses(self):
        s = self.c.day_schedule(self.doc, MON)
        self.assertEqual(s["slots"][0], {"time": "09:00", "status": "past"})
        self.assertEqual(self.slot(MON, "10:30"), "free")
        self.assertEqual(s["slots"][-1]["time"], "17:30")

    def test_weekend_closed(self):
        s = self.c.day_schedule(self.doc, SUN)
        self.assertEqual(s["day_status"], "closed")
        self.assertEqual(s["slots"], [])

    def test_book_and_no_double_booking(self):
        a = self.c.book(self.doc, TUE, "11:00", "Иван Петров", "+7 999 123-45-67")
        self.assertEqual(a["phone"], "+79991234567")
        self.assertEqual(self.slot(TUE, "11:00"), "booked")
        with self.assertRaisesRegex(BookingError, "занято"):
            self.c.book(self.doc, TUE, "11:00", "Другой", "+79990000000")

    def test_cannot_book_past_or_offgrid(self):
        with self.assertRaisesRegex(BookingError, "прошло"):
            self.c.book(self.doc, MON, "09:30", "Иван", "+79991234567")
        with self.assertRaisesRegex(BookingError, "нет в расписании"):
            self.c.book(self.doc, TUE, "11:10", "Иван", "+79991234567")

    def test_closures(self):
        self.c.add_closure(TUE, slot_time="12:00", reason="Перерыв")
        self.assertEqual(self.slot(TUE, "12:00"), "closed")
        with self.assertRaisesRegex(BookingError, "закрыто"):
            self.c.book(self.doc, TUE, "12:00", "Иван", "+79991234567")
        self.c.book(self.doc, TUE, "13:00", "Иван", "+79991234567")
        r = self.c.add_closure(TUE, doctor_id=self.doc, reason="Отпуск")
        self.assertEqual(r["affected_appointments"], 1)
        s = self.c.day_schedule(self.doc, TUE)
        self.assertEqual((s["day_status"], s["reason"]), ("closed", "Отпуск"))
        self.c.delete_closure(r["id"])
        self.assertEqual(self.c.day_schedule(self.doc, TUE)["day_status"], "open")

    def test_cancel_frees_slot_and_checks_phone(self):
        a = self.c.book(self.doc, TUE, "11:00", "Иван", "+79991234567")
        with self.assertRaises(BookingError):
            self.c.cancel_by_patient(a["id"], "+70000000000")
        self.c.cancel_by_patient(a["id"], "+7 (999) 123-45-67")
        self.assertEqual(self.slot(TUE, "11:00"), "free")
        self.c.book(self.doc, TUE, "11:00", "Новый", "+79990000000")

    def test_days_overview(self):
        days = self.c.days_overview(self.doc, MON, 7)
        self.assertEqual([d["status"] for d in days],
                         ["open"] * 5 + ["closed", "closed"])

    def test_validation(self):
        with self.assertRaisesRegex(BookingError, "телефон"):
            self.c.book(self.doc, TUE, "11:00", "Иван", "123")
        with self.assertRaisesRegex(BookingError, "Неверная дата"):
            self.c.day_schedule(self.doc, "07.12.2026")
        with self.assertRaisesRegex(BookingError, "раньше"):
            self.c.add_doctor("Врач", "ЛОР", 30, "18:00", "09:00")


if __name__ == "__main__":
    unittest.main()
