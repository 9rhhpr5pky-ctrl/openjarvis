"""Отчёты владельцу клиники: воронка, работа хирургов, лист ожидания.

Тот же отчёт за неделю раз в понедельник уходит в Telegram (если подключён).
"""

from __future__ import annotations

import asyncio
import json
import logging
from statistics import median

from . import booking, notify

log = logging.getLogger("clinic.reports")


def _n(db, sql: str, *args) -> int:
    return db.one(sql, *args)["n"] or 0


def build(db, tenant: dict, days: int = 30) -> dict:
    tid, since = tenant["id"], f"-{int(days)} days"
    w = "tenant_id = ? AND created_at >= datetime('now', ?)"

    by_source = {r["source"]: r["n"] for r in db.all(
        f"SELECT source, COUNT(*) AS n FROM appointments WHERE {w} GROUP BY source", tid, since)}
    statuses = {r["status"]: r["n"] for r in db.all(
        "SELECT status, COUNT(*) AS n FROM appointments WHERE tenant_id = ? AND date >= date('now', ?) "
        "AND date <= date('now') GROUP BY status", tid, since)}

    consults = db.all(f"SELECT id, client_id, created_at FROM consultations WHERE {w}", tid, since)
    answered, hours, booked_after = 0, [], 0
    for c in consults:
        first = db.one("SELECT MIN(created_at) AS at FROM consult_messages WHERE consultation_id = ? AND author = 'staff'", c["id"])
        if first and first["at"]:
            answered += 1
            hours.append(db.one("SELECT (julianday(?) - julianday(?)) * 24 AS h", first["at"], c["created_at"])["h"])
        if c["client_id"] and db.one("SELECT 1 FROM appointments WHERE client_id = ? AND created_at >= ? AND status != 'cancelled'",
                                     c["client_id"], c["created_at"]):
            booked_after += 1

    est_sent = _n(db, f"SELECT COUNT(*) AS n FROM estimates WHERE {w} AND status != 'draft'", tid, since)
    est_acc = db.one(f"SELECT COUNT(*) AS n, COALESCE(SUM(total), 0) AS s FROM estimates WHERE tenant_id = ? "
                     f"AND status = 'accepted' AND decided_at >= datetime('now', ?)", tid, since)
    signed = _n(db, "SELECT COUNT(*) AS n FROM consents WHERE tenant_id = ? AND signed_at >= datetime('now', ?)", tid, since)
    surgeries = _n(db, "SELECT COUNT(*) AS n FROM recoveries WHERE tenant_id = ? AND surgery_date >= date('now', ?)", tid, since)

    funnel = [
        ("consult", len(consults)), ("consult_answered", answered), ("consult_booked", booked_after),
        ("estimate_sent", est_sent), ("estimate_accepted", est_acc["n"]), ("consent_signed", signed), ("surgeries", surgeries),
    ]

    surgeons = []
    for d in db.all("SELECT id, name_ru, name_kk FROM doctors WHERE tenant_id = ? AND active = 1 ORDER BY sort, id", tid):
        rat = db.one("SELECT AVG(o.score) AS avg, COUNT(*) AS n FROM outcome_ratings o JOIN recoveries r ON r.id = o.recovery_id "
                     "WHERE r.tenant_id = ? AND r.doctor_id = ?", tid, d["id"])
        surgeons.append({
            "id": d["id"], "name_ru": d["name_ru"], "name_kk": d["name_kk"],
            "visits_done": _n(db, "SELECT COUNT(*) AS n FROM appointments WHERE tenant_id = ? AND doctor_id = ? AND status = 'done' "
                                  "AND date >= date('now', ?)", tid, d["id"], since),
            "surgeries": _n(db, "SELECT COUNT(*) AS n FROM recoveries WHERE tenant_id = ? AND doctor_id = ? "
                                "AND surgery_date >= date('now', ?)", tid, d["id"], since),
            "consult_answered": _n(db, "SELECT COUNT(DISTINCT m.consultation_id) AS n FROM consult_messages m "
                                       "JOIN users u ON u.id = m.user_id JOIN consultations c ON c.id = m.consultation_id "
                                       "WHERE c.tenant_id = ? AND u.doctor_id = ? AND m.author = 'staff' AND m.created_at >= datetime('now', ?)",
                                   tid, d["id"], since),
            "alerts": _n(db, "SELECT COUNT(*) AS n FROM recovery_checkins k JOIN recoveries r ON r.id = k.recovery_id "
                             "WHERE r.tenant_id = ? AND r.doctor_id = ? AND k.alert = 1 AND k.created_at >= datetime('now', ?)",
                         tid, d["id"], since),
            "rating": round(rat["avg"], 1) if rat["avg"] is not None else None, "ratings": rat["n"],
        })

    wl = db.one(f"SELECT COUNT(*) AS n, SUM(status = 'booked') AS b FROM waitlist WHERE {w}", tid, since)
    return {
        "days": days,
        "bookings": sum(by_source.values()), "by_source": by_source,
        "done": statuses.get("done", 0), "cancelled": statuses.get("cancelled", 0), "no_show": statuses.get("no_show", 0),
        "funnel": [{"key": k, "n": n} for k, n in funnel],
        "reply_hours": round(median(hours), 1) if hours else None,
        "accepted_sum": est_acc["s"],
        "waitlist": wl["n"] or 0, "waitlist_booked": wl["b"] or 0,
        "surgeons": surgeons,
        "alerts_open": _n(db, "SELECT COUNT(*) AS n FROM recovery_checkins k JOIN recoveries r ON r.id = k.recovery_id "
                              "WHERE r.tenant_id = ? AND k.alert = 1 AND k.alert_seen = 0", tid),
    }


FUNNEL_RU = {"consult": "Фото-консультаций", "consult_answered": "  из них отвечено", "consult_booked": "  записались после",
             "estimate_sent": "Смет отправлено", "estimate_accepted": "Смет принято", "consent_signed": "Согласий подписано",
             "surgeries": "Операций"}


def text(tenant: dict, r: dict) -> str:
    fmt = lambda n: f"{n:,}".replace(",", " ")
    brand = tenant["settings"].get("brand_ru") or tenant["name"]
    lines = [f"📊 {brand}: отчёт за {r['days']} дн.", "",
             f"Записей: {r['bookings']} (сайт {r['by_source'].get('online', 0)}, AI-ассистент {r['by_source'].get('assistant', 0)}, "
             f"лист ожидания {r['by_source'].get('waitlist', 0)}, администратор {r['by_source'].get('admin', 0)})",
             f"Приёмов прошло: {r['done']} · отмен: {r['cancelled']} · не пришли: {r['no_show']}", ""]
    lines += [f"{FUNNEL_RU[f['key']]}: {f['n']}" for f in r["funnel"]]
    if r["reply_hours"] is not None:
        lines.append(f"Ответ на консультацию в среднем за {r['reply_hours']} ч")
    if r["accepted_sum"]:
        lines.append(f"Сумма принятых смет: {fmt(r['accepted_sum'])} ₸")
    lines += ["", "Хирурги:"]
    for s in r["surgeons"]:
        rating = f", оценка {s['rating']}/10" if s["rating"] is not None else ""
        lines.append(f"• {s['name_ru'].split()[0]}: приёмов {s['visits_done']}, операций {s['surgeries']}, "
                     f"ответов {s['consult_answered']}{rating}")
    if r["alerts_open"]:
        lines += ["", f"⚠️ Непросмотренных тревожных отметок: {r['alerts_open']}"]
    return "\n".join(lines)


def send_weekly(db, tenant: dict, *, wait: bool = False) -> bool:
    return notify.send(tenant, text(tenant, build(db, tenant, 7)), wait=wait)


def weekly_due(db, tenant: dict) -> bool:
    """Понедельник после 9:00 по времени клиники, и на этой неделе ещё не отправляли."""
    now = booking.now_local(tenant)
    week = now.strftime("%G-W%V")
    return now.isoweekday() == 1 and now.hour >= 9 and tenant["settings"].get("weekly_report_sent") != week


async def weekly_loop(app, interval: int = 1800) -> None:
    """Фоновая задача: раз в полчаса проверяет, пора ли отправить недельный отчёт.
    На бесплатном Render сервер засыпает — отчёт уйдёт при первом визите после 9:00."""
    while True:
        try:
            db = app.state.db
            for row in db.all("SELECT * FROM tenants"):
                t = dict(row) | {"settings": json.loads(row["settings"] or "{}")}
                if notify.enabled(t) and weekly_due(db, t):
                    send_weekly(db, t)
                    s = t["settings"] | {"weekly_report_sent": booking.now_local(t).strftime("%G-W%V")}
                    db.run("UPDATE tenants SET settings = ? WHERE id = ?", json.dumps(s, ensure_ascii=False), t["id"])
        except Exception as e:
            log.error("WEEKLY REPORT ERROR: %s", e)
        await asyncio.sleep(interval)
