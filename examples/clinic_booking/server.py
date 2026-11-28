"""HTTP-сервер онлайн-записи в клинику (без внешних зависимостей).

Запуск:
    python server.py                      # http://localhost:8000
    ADMIN_PASSWORD=секрет PORT=8080 python server.py

Переменные окружения — см. README.md.
"""

from __future__ import annotations

import csv
import hmac
import io
import json
import os
import re
import threading
import time
from collections import defaultdict, deque
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from clinic import BookingError, Clinic
from notify import Notifier, Scheduler

STATIC_DIR = Path(__file__).parent / "static"
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin")
TRUST_PROXY = os.environ.get("TRUST_PROXY") == "1"  # за nginx/Caddy
clinic: Clinic | None = None
notifier: Notifier | None = None

STATUS_RU = {"booked": "записан", "cancelled": "отменена", "done": "принят",
             "no_show": "не пришёл"}


class RateLimiter:
    """Не больше `limit` событий за `window` секунд с одного ключа (IP)."""

    def __init__(self, limit: int, window: int):
        self.limit, self.window = limit, window
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True


booking_limiter = RateLimiter(limit=10, window=3600)   # записей/отмен в час с IP
login_limiter = RateLimiter(limit=10, window=900)      # неверных паролей за 15 мин


def _public_appointment(a: dict) -> dict:
    """То, что можно вернуть пациенту после записи (без телефона)."""
    keys = ("id", "date", "time", "doctor_name", "specialty", "price",
            "patient_name", "status")
    return {k: a[k] for k in keys}


class Handler(BaseHTTPRequestHandler):
    server_version = "ClinicBooking/2.0"

    # ---------------------------------------------------------------- helpers
    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code: int = 200) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False).encode(),
                   "application/json; charset=utf-8")

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 64 * 1024:
            raise BookingError("Слишком большой запрос")
        if not length:
            return {}
        try:
            data = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise BookingError("Некорректный JSON") from None
        if not isinstance(data, dict):
            raise BookingError("Некорректный JSON")
        return data

    def _ip(self) -> str:
        if TRUST_PROXY:
            fwd = self.headers.get("X-Forwarded-For", "")
            if fwd:
                return fwd.split(",")[0].strip()
        return self.client_address[0]

    def _is_admin(self) -> bool:
        token = self.headers.get("X-Admin-Token", "")
        return hmac.compare_digest(token.encode(), ADMIN_PASSWORD.encode())

    def log_message(self, fmt, *args):
        print(f"{self._ip()} {fmt % args}")

    # ---------------------------------------------------------------- routing
    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        path = url.path.rstrip("/") or "/"
        try:
            if method == "GET" and not path.startswith("/api/"):
                return self._static(path)
            if path.startswith("/api/admin"):
                if not self._is_admin():
                    if not login_limiter.allow(self._ip()):
                        return self._json({"error": "Слишком много попыток входа. "
                                                    "Подождите 15 минут."}, 429)
                    return self._json({"error": "Неверный пароль администратора"}, 401)
                return self._admin(method, path, q)
            return self._public(method, path, q)
        except BookingError as e:
            self._json({"error": str(e)}, 400)
        except Exception as e:  # noqa: BLE001 — не роняем сервер
            print("Внутренняя ошибка:", repr(e))
            self._json({"error": "Внутренняя ошибка сервера"}, 500)

    def _static(self, path: str) -> None:
        name = {"/": "index.html", "/admin": "admin.html"}.get(path)
        if name is None:
            return self._json({"error": "Не найдено"}, 404)
        # Страницу записи можно встраивать на сайт клиники (iframe), панель — нельзя.
        extra = {"X-Frame-Options": "DENY"} if name == "admin.html" else {}
        self._send(200, (STATIC_DIR / name).read_bytes(), "text/html; charset=utf-8", extra)

    # ------------------------------------------------------------ публичное API
    def _public(self, method: str, path: str, q: dict) -> None:
        if method == "GET" and path == "/api/settings":
            return self._json(clinic.public_settings())
        if method == "GET" and path == "/api/doctors":
            return self._json(clinic.list_doctors())
        if method == "GET" and path == "/api/days":
            return self._json(clinic.days_overview(
                q.get("doctor_id"), q.get("from"), q.get("days", 14)))
        if method == "GET" and path == "/api/slots":
            return self._json(clinic.day_schedule(q.get("doctor_id"), q.get("date")))
        if method == "POST" and path in ("/api/appointments", "/api/appointments/cancel"):
            if not booking_limiter.allow(self._ip()):
                return self._json({"error": "Слишком много запросов. Попробуйте позже "
                                            "или позвоните в клинику."}, 429)
            b = self._body()
            if path.endswith("/cancel"):
                appt = clinic.cancel_by_patient(b.get("id"), b.get("phone"))
                return self._json(_public_appointment(appt))
            appt = clinic.book(b.get("doctor_id"), b.get("date"), b.get("time"),
                               b.get("name"), b.get("phone"), b.get("comment", ""),
                               consent=b.get("consent") is True)
            return self._json(_public_appointment(appt), 201)
        self._json({"error": "Не найдено"}, 404)

    # -------------------------------------------------------------- админ API
    def _admin(self, method: str, path: str, q: dict) -> None:
        if method == "GET" and path == "/api/admin/check":
            return self._json({"ok": True, "notifications": notifier.status(),
                               "default_password": ADMIN_PASSWORD == "admin"})

        # --- записи
        if path == "/api/admin/appointments":
            if method == "GET":
                return self._json(clinic.list_appointments(
                    q.get("date"), q.get("doctor_id"), q.get("all") == "1",
                    q.get("q", ""), q.get("date_to")))
            if method == "POST":  # запись по телефону администратором
                b = self._body()
                appt = clinic.book(b.get("doctor_id"), b.get("date"), b.get("time"),
                                   b.get("name"), b.get("phone"), b.get("comment", ""),
                                   consent=bool(b.get("consent")), source="admin")
                return self._json(appt, 201)
        if m := re.fullmatch(r"/api/admin/appointments/(\d+)/(\w+)", path):
            appt_id, action = int(m[1]), m[2]
            if method == "POST" and action in ("cancel", "done", "no_show", "restore"):
                status = {"cancel": "cancelled", "restore": "booked"}.get(action, action)
                return self._json(clinic.set_status(appt_id, status))
            if method == "POST" and action == "reschedule":
                b = self._body()
                return self._json(clinic.reschedule(appt_id, b.get("date"), b.get("time")))
        if method == "GET" and path == "/api/admin/slots":
            return self._json(clinic.day_schedule(q.get("doctor_id"), q.get("date"),
                                                  staff=True))
        if method == "GET" and path == "/api/admin/history":
            return self._json(clinic.patient_history(q.get("phone")))
        if method == "GET" and path == "/api/admin/stats":
            d_from, d_to = self._range(q)
            return self._json({"from": d_from, "to": d_to, **clinic.stats(d_from, d_to)})
        if method == "GET" and path == "/api/admin/export.csv":
            return self._export(q)

        # --- врачи
        if path == "/api/admin/doctors":
            if method == "GET":
                return self._json(clinic.list_doctors(include_inactive=True))
            if method == "POST":
                return self._json(clinic.add_doctor(self._body()), 201)
        if m := re.fullmatch(r"/api/admin/doctors/(\d+)", path):
            if method == "POST":
                return self._json(clinic.update_doctor(int(m[1]), self._body()))
        if m := re.fullmatch(r"/api/admin/doctors/(\d+)/(activate|deactivate)", path):
            if method == "POST":
                clinic.set_doctor_active(int(m[1]), m[2] == "activate")
                return self._json({"ok": True})

        # --- закрытые дни
        if path == "/api/admin/closures":
            if method == "GET":
                return self._json(clinic.list_closures())
            if method == "POST":
                b = self._body()
                return self._json(clinic.add_closure(
                    b.get("date"), b.get("doctor_id"), b.get("time"),
                    b.get("reason", "")), 201)
        if m := re.fullmatch(r"/api/admin/closures/(\d+)", path):
            if method == "DELETE":
                clinic.delete_closure(int(m[1]))
                return self._json({"ok": True})

        # --- настройки и уведомления
        if path == "/api/admin/settings":
            if method == "GET":
                return self._json(clinic.settings())
            if method == "POST":
                return self._json(clinic.update_settings(self._body()))
        if method == "POST" and path == "/api/admin/test-notification":
            notifier.staff("✅ Тестовое уведомление из системы записи: всё работает.")
            return self._json({"ok": True, **notifier.status()})
        self._json({"error": "Не найдено"}, 404)

    @staticmethod
    def _range(q: dict) -> tuple[str, str]:
        today = date.today()
        d_from = q.get("from") or today.replace(day=1).isoformat()
        d_to = q.get("to") or (today + timedelta(days=60)).isoformat()
        return d_from, d_to

    def _export(self, q: dict) -> None:
        d_from, d_to = self._range(q)
        rows = clinic.list_appointments(d_from, q.get("doctor_id"), True, date_to=d_to)
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")  # «;» — Excel в русской локали
        w.writerow(["№", "Дата", "Время", "Врач", "Специальность", "Стоимость",
                    "Пациент", "Телефон", "Комментарий", "Статус", "Источник", "Создана"])
        for a in rows:
            w.writerow([a["id"], a["date"], a["time"], a["doctor_name"], a["specialty"],
                        a["price"], a["patient_name"], a["phone"], a["comment"],
                        STATUS_RU.get(a["status"], a["status"]),
                        "сайт" if a["source"] == "online" else "администратор",
                        a["created_at"]])
        body = buf.getvalue().encode("utf-8-sig")  # BOM — чтобы Excel понял UTF-8
        self._send(200, body, "text/csv; charset=utf-8", {
            "Content-Disposition": f'attachment; filename="zapisi_{d_from}_{d_to}.csv"'})


def main() -> None:
    global clinic, notifier
    db_path = os.environ.get("CLINIC_DB", str(Path(__file__).parent / "clinic.db"))
    clinic = Clinic(db_path, seed_demo=os.environ.get("CLINIC_DEMO", "1") != "0")
    notifier = Notifier()
    clinic.on_event = notifier.on_event
    Scheduler(clinic, notifier).start()

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    if ADMIN_PASSWORD == "admin":
        print("ВНИМАНИЕ: пароль администратора по умолчанию 'admin'. "
              "Задайте ADMIN_PASSWORD перед запуском в работу.")
    print(f"Уведомления: Telegram {'вкл' if notifier.telegram_enabled else 'выкл'}, "
          f"SMS {'вкл' if notifier.sms_enabled else 'выкл'}")
    print(f"Запись пациентов:  http://{host}:{port}/")
    print(f"Панель клиники:    http://{host}:{port}/admin")
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
