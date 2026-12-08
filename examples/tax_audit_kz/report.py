"""Печатный отчёт о самопроверке (HTML). Общий для сервера и веб-демо."""

from __future__ import annotations

import html
import re

from taxaudit import fmt_money

SEV_RU = {"high": "высокий", "medium": "средний", "low": "низкий"}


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


def _parts(a: dict, ai_report: dict | None) -> dict:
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
    r = a.get("reconcile") or {}
    if r.get("has_esf"):
        tax_rows += [("ЭСФ выписано", f"{r['esf_out_count']} шт. · {fmt_money(r['esf_out_total'])}"),
                     ("ЭСФ получено", f"{r['esf_in_count']} шт. · {fmt_money(r['esf_in_total'])}")]
        if r.get("vat_payable") is not None:
            tax_rows.append(("НДС к уплате по ЭСФ", fmt_money(r["vat_payable"])))
    if r.get("has_ledger"):
        tax_rows += [("Начислено по лицевому счёту", fmt_money(r["ledger_accrued"])),
                     ("Уплачено по лицевому счёту", fmt_money(r["ledger_paid"])),
                     ("Пени и штрафы по лицевому счёту",
                      fmt_money(r["ledger_penalty"] + r["ledger_fine"])),
                     ("Долг по лицевому счёту", fmt_money(r["ledger_debt"]))]
    tax_html = "".join(f"<tr><td>{k}</td><td class='num'>{v}</td></tr>" for k, v in tax_rows)
    ai_html = ""
    if ai_report:
        ai_html = (f"<h2>Заключение ИИ</h2><p class='muted'>{e(ai_report['provider'])}, "
                   f"{e(ai_report['created_at'].replace('T', ' '))}</p>"
                   f"<div class='ai'>{_md_to_html(ai_report['text'])}</div>")
    return {"c": c, "t": t, "e": e, "rows": rows, "tax_html": tax_html, "ai_html": ai_html}


REPORT_CSS = """
.tr-report{font:14px/1.5 system-ui,sans-serif;max-width:900px;margin:0 auto;color:#1d2433}
.tr-report h1{font-size:22px;margin-bottom:4px}
.tr-report h2{font-size:17px;margin-top:28px;border-bottom:1px solid #ddd}
.tr-report table{border-collapse:collapse;width:100%}
.tr-report td,.tr-report th{border:1px solid #ddd;padding:6px 8px;vertical-align:top;text-align:left}
.tr-report .num{text-align:right;white-space:nowrap}
.tr-report .muted{color:#667}
.tr-report tr.high td:first-child{color:#b42318;font-weight:600}
.tr-report tr.medium td:first-child{color:#b54708}
.tr-report .badge{display:inline-block;padding:2px 10px;border-radius:10px;background:#eef}
@media print{button{display:none}}
"""


def _notices_html(a: dict) -> str:
    n = a.get("notices")
    if not n or not n["items"]:
        return ""
    e = html.escape
    prob = {"high": "high", "medium": "medium", "low": ""}
    rows = "".join(
        f"<tr class='{prob[i['probability']]}'><td>{e(i['probability_label'])}</td>"
        f"<td><b>{e(i['title'])}</b> · {e(i['kind_label'])}<br>Устранить: {e(i['fix'])}<br>"
        f"Или объяснить: {e(i['explain'])}<br><i>Документы: {e(', '.join(i['documents']))}.</i>"
        f"</td></tr>" for i in n["items"])
    return (f"<h2>Прогноз уведомлений КГД</h2><p>Риск внеплановой проверки: "
            f"<b>{e(n['audit_risk_label'])}</b>. {e(n['audit_note'])}</p>"
            f"<table><tr><th>Вероятность</th><th>Уведомление или вопрос и что делать</th></tr>"
            f"{rows}</table><p class='muted'>{e(n['deadline_note'])}</p>")


def report_body(a: dict, ai_report: dict | None) -> str:
    """Содержимое отчёта без <html>/<head> — для вставки в страницу."""
    p = _parts(a, ai_report)
    c, t, e = p["c"], p["t"], p["e"]
    bin_part = " · БИН/ИИН " + e(c["bin"]) if c["bin"] else ""
    return f"""<div class="tr-report">
<h1>Самопроверка налоговых рисков</h1>
<div class="muted">{e(c['name'])}{bin_part} · {e(t['regime_label'])} · {a['year']} год</div>
<p>Общий уровень риска: <span class="badge">{a['risk']['label']}</span></p>
<h2>Цифры</h2><table>{p['tax_html']}</table>
<p class="muted">{e(t['note'])}</p>
<h2>Найденные риски</h2>
<table><tr><th>Уровень</th><th>Риск и рекомендация</th><th>Сумма</th></tr>{p['rows']}</table>
{_notices_html(a)}
{p['ai_html']}
<p class="muted" style="margin-top:32px">Отчёт построен по банковской выписке и введённым
данным. Это самопроверка, а не аудиторское заключение. Параметры законодательства:
МРП {a['law']['mrp']:.0f} ₸, НДС {a['law']['vat_rate']}%, базовая ставка НБРК
{a['law']['nbrk_base_rate']}% — проверьте их актуальность.</p>
</div>"""


def render_report(a: dict, ai_report: dict | None) -> str:
    """Отдельная HTML-страница отчёта (с кнопкой печати)."""
    title = html.escape(f"Самопроверка налоговых рисков — {a['company']['name']}, {a['year']}")
    return f"""<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8">
<title>{title}</title><style>body{{margin:24px 16px}}{REPORT_CSS}</style></head><body>
<button onclick="print()">Печать / PDF</button>
{report_body(a, ai_report)}
</body></html>"""
