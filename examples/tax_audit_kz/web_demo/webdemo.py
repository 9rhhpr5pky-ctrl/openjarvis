"""Веб-демо: тот же API, что у server.py, но внутри браузера (Pyodide).

Данные живут в SQLite в памяти вкладки. ИИ вызывает страница (Claude
артефакта): здесь только собираются запросы и разбираются ответы — теми же
функциями llm.py, что и в серверной версии.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import date

import llm as ai
import report
from kgd import ESF_STATUSES, LEDGER_KINDS
from taxaudit import CATEGORIES, ENTITY_TYPES, REGIMES, AuditError, Auditor, findings_csv

A = Auditor(":memory:")
A.save_settings({"llm_provider": "anthropic", "anthropic_model": "встроенный в страницу"})
_pending: dict[str, tuple] = {}


A.load_demo(date.today().year)


def handle(method: str, path: str, query_json: str, body_json: str) -> str:
    """Возвращает JSON {"status": код, "data": ответ}."""
    try:
        q = json.loads(query_json or "{}")
        b = json.loads(body_json or "{}")
        return json.dumps({"status": 200, "data": _route(method, path, q, b)},
                          ensure_ascii=False)
    except AuditError as e:
        return json.dumps({"status": 400, "data": {"error": str(e)}}, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"status": 500, "data": {"error": f"Ошибка: {e!r}"}},
                          ensure_ascii=False)


def _route(method: str, path: str, q: dict, b: dict):
    cid = q.get("company_id")
    if path == "/api/session":
        return {"authed": True, "default_password": False}
    if path == "/api/meta":
        return {"categories": CATEGORIES, "regimes": REGIMES, "entity_types": ENTITY_TYPES,
                "esf_statuses": ESF_STATUSES, "ledger_kinds": LEDGER_KINDS}
    if path == "/api/settings":
        s = A.save_settings(b) if method == "POST" else A.settings()
        return {**s, "anthropic_key_set": True, "llm_key_set": False}
    if path == "/api/companies":
        return A.save_company(b) if method == "POST" else A.list_companies()
    if (m := re.fullmatch(r"/api/companies/(\d+)", path)) and method == "DELETE":
        A.delete_company(m.group(1))
        return {"ok": True}
    if path == "/api/demo":
        return A.load_demo(int(b.get("year") or date.today().year))
    if path == "/api/import":
        return A.import_file(b.get("company_id"), b.get("content_b64", ""))
    if path == "/api/years":
        return A.years(cid)
    if path == "/api/transactions":
        if method == "DELETE":
            A.clear_transactions(cid)
            return {"ok": True}
        return A.transactions(cid, q.get("year"), q.get("q", ""), q.get("category", ""),
                              int(q.get("limit", 1000)))
    if m := re.fullmatch(r"/api/transactions/(\d+)", path):
        return A.set_category(m.group(1), b.get("category", ""))
    if path == "/api/sources":
        return A.sources(cid)
    if m := re.fullmatch(r"/api/(esf|ledger)(/import)?", path):
        src, imp = m.group(1), m.group(2)
        if imp:
            fn = A.import_esf if src == "esf" else A.import_ledger
            return fn(b.get("company_id"), b.get("content_b64", ""))
        if method == "DELETE":
            A.clear_source(cid, src)
            return {"ok": True}
        return (A.invoices if src == "esf" else A.ledger)(cid, q.get("year"))
    if path == "/api/declaration":
        if method == "POST":
            return A.save_declaration(b.get("company_id"), b.get("year"), b)
        return A.declaration(cid, q.get("year"))
    if path == "/api/watchlist":
        if method == "POST":
            return A.set_watchlist(b.get("company_id"), b.get("text", ""))
        return A.watchlist(cid)
    if path == "/api/portfolio":
        return A.portfolio(q.get("year") or date.today().year)
    if path == "/api/analysis":
        return A.analyze(cid, q.get("year"))
    if path == "/api/ai/reports":
        return A.ai_reports(cid)
    if path == "/report":
        a = A.analyze(cid, q.get("year"))
        reps = [r for r in A.ai_reports(a["company"]["id"]) if r["year"] == a["year"]]
        return {"html": report.report_body(a, reps[0] if reps else None),
                "css": report.REPORT_CSS,
                "filename": f"tax-audit-{a['year']}.html",
                "page": report.render_report(a, reps[0] if reps else None)}
    if path == "/api/findings.csv":
        a = A.analyze(cid, q.get("year"))
        return {"csv": findings_csv(a), "filename": f"risks-{a['year']}.csv"}
    raise AuditError("Не найдено")


# ------------------------------------------------------------------- ИИ
def _with_system(msgs: list[dict], lang: str | None = None) -> list[dict]:
    """Claude страницы принимает только диалог: инструкции — в первое сообщение."""
    out = ai.with_lang(msgs, lang)
    out[0]["content"] = ai.SYSTEM_PROMPT + "\n\n" + out[0]["content"]
    return out


def ai_prepare(kind: str, body_json: str) -> str:
    """Собрать запрос(ы) к ИИ. Названия и БИН/ИИН маскируются."""
    try:
        b = json.loads(body_json or "{}")
        cid, year = b.get("company_id"), b.get("year")
        m = ai.Masker(True)
        token = secrets.token_hex(8)
        if kind == "report":
            msgs = ai.report_messages(A.analyze(cid, year),
                                      A.transactions(cid, year, limit=1_000_000), m)
            _pending[token] = (kind, m, cid, year)
            out = {"token": token, "batches": [_with_system(msgs, b.get("lang"))]}
        elif kind == "ask":
            msgs = ai.ask_messages(A.analyze(cid, year),
                                   A.transactions(cid, year, limit=1_000_000),
                                   b.get("question", ""), b.get("history"), m)
            _pending[token] = (kind, m, cid, year)
            out = {"token": token, "batches": [_with_system(msgs, b.get("lang"))]}
        elif kind == "notice":
            a = A.analyze(cid, year)
            notice = None
            if b.get("notice_code"):
                notice = next((n for n in a["notices"]["items"]
                               if n["code"] == b["notice_code"]), None)
                if not notice:
                    raise AuditError("Это уведомление больше не прогнозируется — обновите страницу")
            msgs = ai.notice_messages(a, A.transactions(cid, year, limit=1_000_000), notice,
                                      b.get("text", ""), m)
            _pending[token] = (kind, m, cid, year)
            out = {"token": token, "batches": [_with_system(msgs, b.get("lang"))]}
        elif kind == "classify":
            todo = [t for t in A.transactions(cid, year, limit=1_000_000)
                    if t["category_source"] == "default"][:300]
            parts = [todo[i:i + 60] for i in range(0, len(todo), 60)]
            _pending[token] = (kind, m, parts)
            out = {"token": token,
                   "batches": [_with_system(ai.classify_messages(p, m)) for p in parts]}
        else:
            raise AuditError("Неизвестная задача ИИ")
        return json.dumps({"status": 200, "data": out}, ensure_ascii=False)
    except AuditError as e:
        return json.dumps({"status": 400, "data": {"error": str(e)}}, ensure_ascii=False)


def ai_finish(token: str, texts_json: str) -> str:
    """Разобрать ответы ИИ, вернуть настоящие названия, сохранить результат."""
    texts = json.loads(texts_json)
    item = _pending.pop(token, None)
    if not item:
        return json.dumps({"status": 400, "data": {"error": "Запрос устарел"}})
    kind, m = item[0], item[1]
    if kind == "report":
        _, _, cid, year = item
        data = A.save_ai_report(cid, year, "Claude (демо)", m.unmask(texts[0]))
    elif kind in ("ask", "notice"):
        data = {"answer": m.unmask(texts[0])}
    else:
        parts = item[2]
        checked = changed = 0
        for part, text in zip(parts, texts):
            res = ai.parse_classification(text or "", part)
            checked += len(part)
            for t in part:
                new = res.get(t["id"])
                if new:
                    A.set_category(t["id"], new, source="ai")
                    changed += new != t["category"]
        data = {"checked": checked, "changed": changed}
    return json.dumps({"status": 200, "data": data}, ensure_ascii=False)
