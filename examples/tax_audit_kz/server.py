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
import html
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
from taxaudit import (CATEGORIES, ENTITY_TYPES, REGIMES, AuditError, Auditor,
                      demo_rows, findings_csv, fmt_money, make_id)

STATIC_DIR = Path(__file__).parent / "static"
APP_PASSWORD = os.environ.get("APP_PASSWORD", "admin")
SESSION_TTL = 12 * 3600
auditor: Auditor | None = None
sessions: dict[str, float] = {}
_sessions_lock = threading.Lock()
_login_fails: dict[str, list[float]] = {}

SEV_RU = {"high": "высокий", "medium": "средний", "low": "низкий"}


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
                               "entity_types": ENTITY_TYPES})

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
            comp = A.save_company({"name": "ТОО «Демо Казахстан»",
                                   "bin": make_id("05054000111"),
                                   "entity_type": "too", "regime": "simplified"})
            res = A.import_rows(comp["id"], demo_rows(year))
            A.save_declaration(comp["id"], year, {
                "declared_income": 40_000_000, "declared_tax": 1_600_000,
                "paid_tax": 1_600_000, "due_date": f"{year}-03-25"})
            A.set_watchlist(comp["id"], make_id("08054000321") + " бездействующий (пример)")
            return self._json({"company": comp, **res})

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
        if path == "/api/analysis" and method == "GET":
            return self._json(A.analyze(cid, q.get("year")))

        # --- ИИ
        if path.startswith("/api/ai/") and method == "POST":
            b = self._body()
            cid, year = b.get("company_id"), b.get("year")
            model = ai.LLM(A.settings())
            if path == "/api/ai/report":
                analysis = A.analyze(cid, year)
                text = ai.report(model, analysis, A.transactions(cid, year, limit=1_000_000))
                return self._json(A.save_ai_report(cid, year, model.label, text))
            if path == "/api/ai/ask":
                analysis = A.analyze(cid, year)
                text = ai.ask(model, analysis, A.transactions(cid, year, limit=1_000_000),
                              b.get("question", ""), b.get("history"))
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


def _md_to_html(text: str) -> str:
    """Минимальный Markdown → HTML (заголовки, списки, жирный) с экранированием."""
    out, in_list = [], None
    for line in text.splitlines():
        s = html.escape(line.rstrip())
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<i>\1</i>", s)
        tag = "ol" if re.match(r"\s*\d+[.)]\s", s) else "ul" if re.match(r"\s*[-*]\s", s) else None
        if in_list and tag != in_list:
            out.append(f"</{in_list}>")
            in_list = None
        if tag:
            if not in_list:
                out.append(f"<{tag}>")
                in_list = tag
            out.append("<li>" + re.sub(r"^\s*(\d+[.)]|[-*])\s", "", s) + "</li>")
        elif m := re.match(r"(#{1,4})\s+(.*)", s):
            lvl = min(len(m.group(1)) + 1, 4)
            out.append(f"<h{lvl}>{m.group(2)}</h{lvl}>")
        elif s.strip():
            out.append(f"<p>{s}</p>")
    if in_list:
        out.append(f"</{in_list}>")
    return "\n".join(out)


def render_report(a: dict, ai_report: dict | None) -> str:
    c, s, t = a["company"], a["summary"], a["tax"]
    e = html.escape
    rows = "".join(
        f"<tr class='{f['severity']}'><td>{SEV_RU[f['severity']]}</td><td><b>{e(f['title'])}"
        f"</b><br>{e(f['details'])}<br><i>{e(f['recommendation'])}</i></td>"
        f"<td class='num'>{fmt_money(f['amount']) if f['amount'] else ''}</td></tr>"
        for f in a["findings"]) or "<tr><td colspan=3>Рисков не найдено</td></tr>"
    tax_rows = [("Выручка по выписке", fmt_money(s["income"])),
                ("Все поступления", fmt_money(s["total_in"])),
                ("Все списания", fmt_money(s["total_out"]))]
    if t.get("estimated_tax") is not None:
        tax_rows.append((f"Оценка налога ({t['rate']}%)", fmt_money(t["estimated_tax"])))
    for key, label in (("income_gap", "Расхождение дохода с декларацией"),
                       ("tax_gap", "Расхождение налога с декларацией"),
                       ("penalty", "Пеня (оценка)"), ("fine", "Штраф (оценка)")):
        if t.get(key):
            tax_rows.append((label, fmt_money(t[key])))
    tax_html = "".join(f"<tr><td>{k}</td><td class='num'>{v}</td></tr>" for k, v in tax_rows)
    ai_html = ""
    if ai_report:
        ai_html = (f"<h2>Заключение ИИ</h2><p class='muted'>{e(ai_report['provider'])}, "
                   f"{e(ai_report['created_at'].replace('T', ' '))}</p>"
                   f"<div class='ai'>{_md_to_html(ai_report['text'])}</div>")
    return f"""<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8">
<title>Самопроверка налоговых рисков — {e(c['name'])}, {a['year']}</title>
<style>
body{{font:14px/1.5 system-ui,sans-serif;max-width:900px;margin:24px auto;padding:0 16px;color:#1d2433}}
h1{{font-size:22px;margin-bottom:4px}} h2{{font-size:17px;margin-top:28px;border-bottom:1px solid #ddd}}
table{{border-collapse:collapse;width:100%}} td,th{{border:1px solid #ddd;padding:6px 8px;vertical-align:top;text-align:left}}
.num{{text-align:right;white-space:nowrap}} .muted{{color:#667}}
tr.high td:first-child{{color:#b42318;font-weight:600}} tr.medium td:first-child{{color:#b54708}}
.badge{{display:inline-block;padding:2px 10px;border-radius:10px;background:#eef}}
@media print{{button{{display:none}}}}
</style></head><body>
<button onclick="print()">Печать / PDF</button>
<h1>Самопроверка налоговых рисков</h1>
<div class="muted">{e(c['name'])}{' · БИН/ИИН ' + e(c['bin']) if c['bin'] else ''} ·
{e(t['regime_label'])} · {a['year']} год</div>
<p>Общий уровень риска: <span class="badge">{a['risk']['label']}</span></p>
<h2>Цифры</h2><table>{tax_html}</table>
<p class="muted">{e(t['note'])}</p>
<h2>Найденные риски</h2>
<table><tr><th>Уровень</th><th>Риск и рекомендация</th><th>Сумма</th></tr>{rows}</table>
{ai_html}
<p class="muted" style="margin-top:32px">Отчёт построен по банковской выписке и введённым
данным. Это самопроверка, а не аудиторское заключение. Параметры законодательства:
МРП {a['law']['mrp']:.0f} ₸, НДС {a['law']['vat_rate']}%, базовая ставка НБРК
{a['law']['nbrk_base_rate']}% — проверьте их актуальность.</p>
</body></html>"""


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
