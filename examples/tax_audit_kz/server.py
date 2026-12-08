"""Веб-сервер «Налоговый аудит РК» (без внешних зависимостей).

Запуск:
    APP_PASSWORD=секрет python server.py        # http://127.0.0.1:8010

Переменные окружения:
    APP_PASSWORD   пароль входа (по умолчанию admin — смените!)
    HOST, PORT     адрес (по умолчанию 127.0.0.1:8010 — только этот компьютер)
    TAXAUDIT_DB    файл базы (по умолчанию taxaudit.db)
    LLM_API_KEY    ключ для OpenAI-совместимого сервера, если он нужен
    ANTHROPIC_API_KEY  ключ Claude (или вход через `ant auth login`)
"""

from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import llm as ai
from report import render_report
from kgd import ESF_STATUSES, LEDGER_KINDS
from taxaudit import CATEGORIES, ENTITY_TYPES, REGIMES, AuditError, Auditor, findings_csv

STATIC_DIR = Path(__file__).parent / "static"
APP_PASSWORD = os.environ.get("APP_PASSWORD", "admin")
SESSION_TTL = 12 * 3600
auditor: Auditor | None = None
sessions: dict[str, float] = {}
_sessions_lock = threading.Lock()
_login_fails: dict[str, list[float]] = {}


def _login_allowed(ip: str) -> bool:
    now = time.monotonic()
    fails = [t for t in _login_fails.get(ip, []) if t > now - 900]
    _login_fails[ip] = fails
    return len(fails) < 10


class Handler(BaseHTTPRequestHandler):
    server_version = "TaxAuditKZ/1.0"

    # ---------------------------------------------------------------- helpers
    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code: int = 200, extra: dict | None = None) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False).encode(),
                   "application/json; charset=utf-8", extra)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 30 * 1024 * 1024:
            raise AuditError("Файл слишком большой (максимум ~20 МБ)")
        if not length:
            return {}
        try:
            data = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise AuditError("Некорректный JSON") from None
        if not isinstance(data, dict):
            raise AuditError("Некорректный JSON")
        return data

    def _token(self) -> str:
        m = re.search(r"(?:^|;\s*)ta_session=([\w-]+)", self.headers.get("Cookie", ""))
        return m.group(1) if m else ""

    def _authed(self) -> bool:
        tok = self._token()
        with _sessions_lock:
            exp = sessions.get(tok)
            if exp and exp > time.time():
                return True
            sessions.pop(tok, None)
        return False

    def log_message(self, fmt, *args):
        print(f"{self.client_address[0]} {fmt % args}")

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
            if method == "GET" and path == "/":
                return self._send(200, (STATIC_DIR / "index.html").read_bytes(),
                                  "text/html; charset=utf-8")
            if method == "GET" and path == "/i18n_kk.js":
                return self._send(200, (STATIC_DIR / "i18n_kk.js").read_bytes(),
                                  "text/javascript; charset=utf-8")
            if path == "/api/login" and method == "POST":
                return self._login()
            if path == "/api/session" and method == "GET":
                return self._json({"authed": self._authed(),
                                   "default_password": APP_PASSWORD == "admin"})
            if not self._authed():
                return self._json({"error": "Нужно войти"}, 401)
            # Простая защита от CSRF: изменения только с заголовком нашего фронтенда.
            if method != "GET" and self.headers.get("X-Requested-With") != "taxaudit":
                return self._json({"error": "Запрос отклонён"}, 403)
            if method == "GET" and path == "/report":
                return self._report(q)
            if method == "GET" and path == "/api/findings.csv":
                a = auditor.analyze(q.get("company_id"), q.get("year"))
                return self._send(200, findings_csv(a).encode(), "text/csv; charset=utf-8",
                                  {"Content-Disposition":
                                   f'attachment; filename="risks-{a["year"]}.csv"'})
            return self._api(method, path, q)
        except AuditError as e:
            self._json({"error": str(e)}, 400)
        except Exception as e:  # noqa: BLE001 — сервер не должен падать
            print("Внутренняя ошибка:", repr(e))
            self._json({"error": "Внутренняя ошибка сервера"}, 500)

    def _login(self) -> None:
        ip = self.client_address[0]
        if not _login_allowed(ip):
            return self._json({"error": "Слишком много попыток. Подождите 15 минут."}, 429)
        pw = str(self._body().get("password", ""))
        if not hmac.compare_digest(pw.encode(), APP_PASSWORD.encode()):
            _login_fails.setdefault(ip, []).append(time.monotonic())
            return self._json({"error": "Неверный пароль"}, 401)
        tok = secrets.token_urlsafe(32)
        with _sessions_lock:
            sessions[tok] = time.time() + SESSION_TTL
        self._json({"ok": True}, extra={
            "Set-Cookie": f"ta_session={tok}; HttpOnly; SameSite=Strict; Path=/; "
                          f"Max-Age={SESSION_TTL}"})

    # -------------------------------------------------------------------- API
    def _api(self, method: str, path: str, q: dict) -> None:
        A = auditor
        if path == "/api/logout" and method == "POST":
            with _sessions_lock:
                sessions.pop(self._token(), None)
            return self._json({"ok": True}, extra={
                "Set-Cookie": "ta_session=; Max-Age=0; Path=/"})
        if path == "/api/meta" and method == "GET":
            return self._json({"categories": CATEGORIES, "regimes": REGIMES,
                               "entity_types": ENTITY_TYPES, "esf_statuses": ESF_STATUSES,
                               "ledger_kinds": LEDGER_KINDS})

        # --- настройки
        if path == "/api/settings":
            if method == "GET":
                return self._json(self._public_settings(A.settings()))
            if method == "POST":
                return self._json(self._public_settings(A.save_settings(self._body())))
        if path == "/api/ai/test" and method == "POST":
            model = ai.LLM(A.settings())
            text = model.chat([{"role": "user", "content":
                                "Ответь одним словом: готов?"}], effort="low", max_tokens=2000)
            return self._json({"ok": True, "provider": model.label, "reply": text[:200]})

        # --- компании
        if path == "/api/companies":
            if method == "GET":
                return self._json(A.list_companies())
            if method == "POST":
                return self._json(A.save_company(self._body()))
        if m := re.fullmatch(r"/api/companies/(\d+)", path):
            if method == "DELETE":
                A.delete_company(m.group(1))
                return self._json({"ok": True})
        if path == "/api/demo" and method == "POST":
            year = int(self._body().get("year") or time.localtime().tm_year)
            return self._json(A.load_demo(year))

        cid = q.get("company_id")
        # --- выписки и операции
        if path == "/api/import" and method == "POST":
            b = self._body()
            return self._json(A.import_file(b.get("company_id"), b.get("content_b64", "")))
        if path == "/api/years" and method == "GET":
            return self._json(A.years(cid))
        if path == "/api/transactions":
            if method == "GET":
                return self._json(A.transactions(cid, q.get("year"), q.get("q", ""),
                                                 q.get("category", ""),
                                                 int(q.get("limit", 1000))))
            if method == "DELETE":
                A.clear_transactions(cid)
                return self._json({"ok": True})
        if (m := re.fullmatch(r"/api/transactions/(\d+)", path)) and method == "POST":
            return self._json(A.set_category(m.group(1), self._body().get("category", "")))

        # --- ЭСФ и лицевой счёт (выгрузки из ИС ЭСФ и КНП)
        if path == "/api/sources" and method == "GET":
            return self._json(A.sources(cid))
        if m := re.fullmatch(r"/api/(esf|ledger)(/import)?", path):
            src, imp = m.group(1), m.group(2)
            if imp and method == "POST":
                b = self._body()
                fn = A.import_esf if src == "esf" else A.import_ledger
                return self._json(fn(b.get("company_id"), b.get("content_b64", "")))
            if not imp and method == "GET":
                fn = A.invoices if src == "esf" else A.ledger
                return self._json(fn(cid, q.get("year")))
            if not imp and method == "DELETE":
                A.clear_source(cid, src)
                return self._json({"ok": True})

        # --- декларация, проблемные контрагенты
        if path == "/api/declaration":
            if method == "GET":
                return self._json(A.declaration(cid, q.get("year")))
            if method == "POST":
                b = self._body()
                return self._json(A.save_declaration(b.get("company_id"), b.get("year"), b))
        if path == "/api/watchlist":
            if method == "GET":
                return self._json(A.watchlist(cid))
            if method == "POST":
                b = self._body()
                return self._json(A.set_watchlist(b.get("company_id"), b.get("text", "")))

        # --- анализ
        if path == "/api/portfolio" and method == "GET":
            return self._json(A.portfolio(q.get("year") or time.localtime().tm_year))
        if path == "/api/analysis" and method == "GET":
            return self._json(A.analyze(cid, q.get("year")))

        # --- ИИ
        if path.startswith("/api/ai/") and method == "POST":
            b = self._body()
            cid, year = b.get("company_id"), b.get("year")
            model = ai.LLM(A.settings())
            if path == "/api/ai/report":
                analysis = A.analyze(cid, year)
                text = ai.report(model, analysis, A.transactions(cid, year, limit=1_000_000),
                                 lang=lang)
                return self._json(A.save_ai_report(cid, year, model.label, text))
            lang = b.get("lang", "ru")
            if path == "/api/ai/notice":
                analysis = A.analyze(cid, year)
                notice = _notice(analysis, b.get("notice_code"))
                text = ai.notice_reply(model, analysis, A.transactions(cid, year, limit=1_000_000),
                                       notice, b.get("text", ""), lang=lang)
                return self._json({"answer": text})
            if path == "/api/ai/ask":
                analysis = A.analyze(cid, year)
                text = ai.ask(model, analysis, A.transactions(cid, year, limit=1_000_000),
                              b.get("question", ""), b.get("history"), lang=lang)
                return self._json({"answer": text})
            if path == "/api/ai/classify":
                todo = [t for t in A.transactions(cid, year, limit=1_000_000)
                        if t["category_source"] == "default"][:600]
                if not todo:
                    return self._json({"checked": 0, "changed": 0})
                result = ai.classify(model, todo)
                changed = 0
                for t in todo:
                    new = result.get(t["id"])
                    if new:
                        A.set_category(t["id"], new, source="ai")
                        changed += new != t["category"]
                return self._json({"checked": len(todo), "changed": changed})
        if path == "/api/ai/reports" and method == "GET":
            return self._json(A.ai_reports(cid))

        self._json({"error": "Не найдено"}, 404)

    @staticmethod
    def _public_settings(s: dict) -> dict:
        s = dict(s)
        s["anthropic_key_set"] = bool(os.environ.get("ANTHROPIC_API_KEY"))
        s["llm_key_set"] = bool(os.environ.get("LLM_API_KEY"))
        return s

    # ------------------------------------------------------ печатный отчёт
    def _report(self, q: dict) -> None:
        a = auditor.analyze(q.get("company_id"), q.get("year"))
        reports = [r for r in auditor.ai_reports(a["company"]["id"])
                   if r["year"] == a["year"]]
        self._send(200, render_report(a, reports[0] if reports else None).encode(),
                   "text/html; charset=utf-8")


def _notice(analysis: dict, code) -> dict | None:
    if not code:
        return None
    for n in analysis["notices"]["items"]:
        if n["code"] == code:
            return n
    raise AuditError("Это уведомление больше не прогнозируется — обновите страницу")


def main() -> None:
    global auditor
    auditor = Auditor(os.environ.get("TAXAUDIT_DB", "taxaudit.db"))
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8010"))
    if APP_PASSWORD == "admin":
        print("ВНИМАНИЕ: пароль по умолчанию «admin». Задайте APP_PASSWORD.")
    print(f"Налоговый аудит РК: http://{host}:{port}/")
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
