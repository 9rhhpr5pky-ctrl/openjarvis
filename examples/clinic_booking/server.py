"""HTTP-сервер онлайн-записи в клинику (без внешних зависимостей).

Запуск:
    python server.py                      # http://localhost:8000
    ADMIN_PASSWORD=секрет PORT=8080 python server.py
"""

from __future__ import annotations

import hmac
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from clinic import BookingError, Clinic

STATIC_DIR = Path(__file__).parent / "static"
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin")
clinic: Clinic | None = None


def _public_appointment(a: dict) -> dict:
    """То, что можно вернуть пациенту после записи."""
    keys = ("id", "date", "time", "doctor_name", "specialty", "patient_name", "status")
    return {k: a[k] for k in keys}


class Handler(BaseHTTPRequestHandler):
    server_version = "ClinicBooking/1.0"

    # ---------------------------------------------------------------- helpers
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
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
        except json.JSONDecodeError:
            raise BookingError("Некорректный JSON") from None
        if not isinstance(data, dict):
            raise BookingError("Некорректный JSON")
        return data

    def _is_admin(self) -> bool:
        token = self.headers.get("X-Admin-Token", "")
        return hmac.compare_digest(token.encode(), ADMIN_PASSWORD.encode())

    def log_message(self, fmt, *args):  # короче стандартного лога
        print(f"{self.address_string()} {fmt % args}")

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
        self._send(200, (STATIC_DIR / name).read_bytes(), "text/html; charset=utf-8")

    def _public(self, method: str, path: str, q: dict) -> None:
        if method == "GET" and path == "/api/doctors":
            return self._json(clinic.list_doctors())
        if method == "GET" and path == "/api/days":
            return self._json(clinic.days_overview(
                q.get("doctor_id"), q.get("from"), q.get("days", 14)))
        if method == "GET" and path == "/api/slots":
            return self._json(clinic.day_schedule(q.get("doctor_id"), q.get("date")))
        if method == "POST" and path == "/api/appointments":
            b = self._body()
            appt = clinic.book(b.get("doctor_id"), b.get("date"), b.get("time"),
                               b.get("name"), b.get("phone"), b.get("comment", ""))
            return self._json(_public_appointment(appt), 201)
        if method == "POST" and path == "/api/appointments/cancel":
            b = self._body()
            appt = clinic.cancel_by_patient(b.get("id"), b.get("phone"))
            return self._json(_public_appointment(appt))
        self._json({"error": "Не найдено"}, 404)

    def _admin(self, method: str, path: str, q: dict) -> None:
        if method == "GET" and path == "/api/admin/check":
            return self._json({"ok": True})
        if method == "GET" and path == "/api/admin/appointments":
            return self._json(clinic.list_appointments(
                q.get("date"), q.get("doctor_id"), q.get("all") == "1"))
        if m := re.fullmatch(r"/api/admin/appointments/(\d+)/(cancel|done)", path):
            if method == "POST":
                fn = clinic.cancel_by_admin if m[2] == "cancel" else clinic.mark_done
                return self._json(fn(int(m[1])))
        if path == "/api/admin/doctors":
            if method == "GET":
                return self._json(clinic.list_doctors(include_inactive=True))
            if method == "POST":
                b = self._body()
                return self._json(clinic.add_doctor(
                    b.get("name"), b.get("specialty"), b.get("slot_minutes", 30),
                    b.get("work_start", "09:00"), b.get("work_end", "18:00"),
                    b.get("work_days", "1,2,3,4,5")), 201)
        if m := re.fullmatch(r"/api/admin/doctors/(\d+)/(activate|deactivate)", path):
            if method == "POST":
                clinic.set_doctor_active(int(m[1]), m[2] == "activate")
                return self._json({"ok": True})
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
        self._json({"error": "Не найдено"}, 404)


def main() -> None:
    global clinic
    db_path = os.environ.get("CLINIC_DB", str(Path(__file__).parent / "clinic.db"))
    clinic = Clinic(db_path)
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    if ADMIN_PASSWORD == "admin":
        print("ВНИМАНИЕ: пароль администратора по умолчанию 'admin'. "
              "Задайте ADMIN_PASSWORD перед запуском в работу.")
    print(f"Запись пациентов:  http://{host}:{port}/")
    print(f"Панель клиники:    http://{host}:{port}/admin")
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
