"""Послеоперационное сопровождение: дневник восстановления пациента.

- Клиника открывает сопровождение после операции (пациент, хирург, дата, памятка).
- Пациент каждый день отмечает самочувствие: боль, отёк, температуру, тревожные
  симптомы, может приложить фото (хранятся так же защищённо, как фото консультаций).
- Тревожная отметка (сильная боль, температура, кровотечение и т. п.) сразу
  подсвечивается в панели клиники, а пациенту показывается, куда звонить.
- План контрольных визитов: снятие швов, осмотры через 1, 3, 6 месяцев.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

from . import consult
from .booking import now_local

SCHEMA = """
CREATE TABLE IF NOT EXISTS recoveries (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id     INTEGER NOT NULL REFERENCES tenants(id),
    client_id     INTEGER NOT NULL REFERENCES users(id),
    doctor_id     INTEGER REFERENCES doctors(id),
    service_id    INTEGER REFERENCES services(id),
    surgery_date  TEXT NOT NULL,                   -- YYYY-MM-DD
    instructions  TEXT NOT NULL DEFAULT '',        -- памятка пациенту от хирурга
    status        TEXT NOT NULL DEFAULT 'active',  -- active | finished
    created_by    INTEGER REFERENCES users(id),
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_recovery_tenant ON recoveries(tenant_id, status);
CREATE INDEX IF NOT EXISTS ix_recovery_client ON recoveries(client_id);

CREATE TABLE IF NOT EXISTS recovery_checkins (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    recovery_id   INTEGER NOT NULL REFERENCES recoveries(id) ON DELETE CASCADE,
    day           TEXT NOT NULL,                   -- дата отметки (местное время)
    pain          INTEGER NOT NULL,                -- 0..10
    swelling      INTEGER NOT NULL,                -- 0 нет, 1 слабый, 2 средний, 3 сильный
    temperature   REAL,
    flags         TEXT NOT NULL DEFAULT '[]',      -- тревожные симптомы
    note          TEXT NOT NULL DEFAULT '',
    alert         INTEGER NOT NULL DEFAULT 0,
    alert_seen    INTEGER NOT NULL DEFAULT 0,
    staff_reply   TEXT NOT NULL DEFAULT '',
    staff_name    TEXT NOT NULL DEFAULT '',
    replied_at    TEXT,
    client_unread INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_checkin_recovery ON recovery_checkins(recovery_id);

CREATE TABLE IF NOT EXISTS recovery_photos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id     INTEGER NOT NULL REFERENCES tenants(id),
    recovery_id   INTEGER NOT NULL REFERENCES recoveries(id) ON DELETE CASCADE,
    checkin_id    INTEGER NOT NULL REFERENCES recovery_checkins(id) ON DELETE CASCADE,
    file          TEXT NOT NULL,
    width         INTEGER NOT NULL,
    height        INTEGER NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS outcome_ratings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    recovery_id   INTEGER NOT NULL REFERENCES recoveries(id) ON DELETE CASCADE,
    month         INTEGER NOT NULL,                -- 1 | 3 | 6 месяцев после операции
    score         INTEGER NOT NULL,                -- 1..10
    comment       TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (recovery_id, month)
);

CREATE TABLE IF NOT EXISTS recovery_milestones (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    recovery_id   INTEGER NOT NULL REFERENCES recoveries(id) ON DELETE CASCADE,
    title_ru      TEXT NOT NULL,
    title_kk      TEXT NOT NULL DEFAULT '',
    due_date      TEXT NOT NULL,
    done          INTEGER NOT NULL DEFAULT 0
);
"""

# Тревожные симптомы: любой из них → отметка «требует внимания».
FLAGS = {
    "bleeding": ("Кровотечение или промокшая повязка", "Қан кету немесе таңғыштың суланып қалуы"),
    "fever": ("Температура 38 °C и выше, озноб", "38 °C және одан жоғары температура, қалтырау"),
    "severe_pain": ("Резкая боль, не проходит от обезболивающего", "Ауруды басатын дәрі көмектеспейтін қатты ауырсыну"),
    "one_side": ("Отёк или синяк резко увеличился с одной стороны", "Ісік не көгеру бір жақта күрт ұлғайды"),
    "discharge": ("Гной, неприятный запах, покраснение шва", "Іріңдеу, жағымсыз иіс, тігістің қызаруы"),
    "breathing": ("Одышка, боль в груди, боль/отёк ноги", "Ентігу, кеуде ауыруы, аяқтың ауыруы/ісінуі"),
    "vision": ("Ухудшение зрения, сильная боль в глазу", "Көру нашарлауы, көздің қатты ауыруы"),
}
EMERGENCY = {"breathing"}  # при этих — сразу 103

# План контрольных визитов по умолчанию (дней после операции).
DEFAULT_MILESTONES = [
    (1, "Звонок хирурга: как прошла первая ночь", "Хирургтің қоңырауы: алғашқы түн қалай өтті"),
    (7, "Осмотр и снятие швов", "Тексеру және тігісті алу"),
    (30, "Контрольный осмотр через месяц", "Бір айдан кейінгі бақылау тексеруі"),
    (90, "Контрольный осмотр через 3 месяца", "3 айдан кейінгі бақылау тексеруі"),
    (180, "Итоговый осмотр и фото «после»", "Қорытынды тексеру және «кейін» фотосы"),
]

# Когда просить оценить результат: месяц → дней после операции.
RATING_MONTHS = {1: 30, 3: 90, 6: 180}

MAX_PHOTOS_PER_CHECKIN = 3
MAX_CHECKINS_PER_DAY = 3


class RecoveryError(consult.ConsultError):
    pass


def ensure_schema(db) -> None:
    from .db import add_column
    db.conn.executescript(SCHEMA)
    add_column(db, "recovery_photos", "angle", "TEXT NOT NULL DEFAULT ''")


def today(tenant: dict) -> date:
    return now_local(tenant).date()


def is_alert(pain: int, temperature: float | None, flags: list[str]) -> bool:
    return pain >= 7 or (temperature is not None and temperature >= 38.0) or bool(flags)


def create(db, tenant: dict, *, client_id: int, doctor_id: int | None, service_id: int | None,
           surgery_date: str, instructions: str, created_by: int, milestones: bool = True) -> int:
    try:
        d = date.fromisoformat(surgery_date)
    except ValueError:
        raise RecoveryError("bad_date", "Неверная дата операции")
    if abs((d - today(tenant)).days) > 365:
        raise RecoveryError("bad_date", "Дата операции слишком далеко")
    if db.one("SELECT 1 FROM recoveries WHERE tenant_id = ? AND client_id = ? AND status = 'active'",
              tenant["id"], client_id):
        raise RecoveryError("exists", "У пациента уже есть активное сопровождение")
    with db.tx():
        rid = db.run("INSERT INTO recoveries(tenant_id, client_id, doctor_id, service_id, surgery_date, instructions, "
                     "created_by) VALUES (?,?,?,?,?,?,?)", tenant["id"], client_id, doctor_id, service_id,
                     d.isoformat(), instructions.strip(), created_by)
        if milestones:
            for days, ru, kk in DEFAULT_MILESTONES:
                db.run("INSERT INTO recovery_milestones(recovery_id, title_ru, title_kk, due_date) VALUES (?,?,?,?)",
                       rid, ru, kk, (d + timedelta(days=days)).isoformat())
    return rid


def get(db, tenant: dict, rid: int) -> dict | None:
    return db.one("SELECT r.*, u.name AS client_name, u.login AS client_phone, "
                  "d.name_ru AS doctor_name_ru, d.name_kk AS doctor_name_kk, "
                  "s.name_ru AS service_name_ru, s.name_kk AS service_name_kk FROM recoveries r "
                  "JOIN users u ON u.id = r.client_id LEFT JOIN doctors d ON d.id = r.doctor_id "
                  "LEFT JOIN services s ON s.id = r.service_id WHERE r.id = ? AND r.tenant_id = ?", rid, tenant["id"])


def checkins(db, rid: int) -> list[dict]:
    rows = db.all("SELECT * FROM recovery_checkins WHERE recovery_id = ? ORDER BY id DESC", rid)
    photos: dict[int, list] = {}
    for p in db.all("SELECT id, checkin_id, angle FROM recovery_photos WHERE recovery_id = ? ORDER BY id", rid):
        photos.setdefault(p["checkin_id"], []).append(p)
    for r in rows:
        r["flags"] = json.loads(r["flags"])
        r["photo_items"] = [{"id": p["id"], "angle": p["angle"]} for p in photos.get(r["id"], [])]
        r["photos"] = [p["id"] for p in r["photo_items"]]
    return rows


def milestones(db, rid: int) -> list[dict]:
    return db.all("SELECT * FROM recovery_milestones WHERE recovery_id = ? ORDER BY due_date, id", rid)


def add_checkin(db, tenant: dict, recovery: dict, *, pain: int, swelling: int, temperature: float | None,
                flags: list[str], note: str, photos: list[bytes], angles: list[str] | None = None) -> dict:
    if recovery["status"] != "active":
        raise RecoveryError("finished", "Сопровождение завершено")
    if not 0 <= pain <= 10 or not 0 <= swelling <= 3:
        raise RecoveryError("bad_value", "Неверные значения")
    if temperature is not None and not 34.0 <= temperature <= 43.0:
        raise RecoveryError("bad_temp", "Проверьте температуру")
    flags = [f for f in dict.fromkeys(flags) if f in FLAGS]
    if len(photos) > MAX_PHOTOS_PER_CHECKIN:
        raise RecoveryError("too_many_photos", f"Не больше {MAX_PHOTOS_PER_CHECKIN} фото")
    day = today(tenant).isoformat()
    n = db.one("SELECT COUNT(*) AS n FROM recovery_checkins WHERE recovery_id = ? AND day = ?", recovery["id"], day)["n"]
    if n >= MAX_CHECKINS_PER_DAY:
        raise RecoveryError("too_many", "Сегодня уже есть отметки — если что-то беспокоит, позвоните в клинику")
    processed = [consult.process_image(p) for p in photos]
    alert = is_alert(pain, temperature, flags)
    with db.tx():
        cid = db.run("INSERT INTO recovery_checkins(recovery_id, day, pain, swelling, temperature, flags, note, alert) "
                     "VALUES (?,?,?,?,?,?,?,?)", recovery["id"], day, pain, swelling, temperature,
                     json.dumps(flags), note.strip()[:2000], int(alert))
    for (full, thumb, w, h), angle in zip(processed, consult.clean_angles(angles, len(processed))):
        name = consult.write_files(tenant, full, thumb)
        db.run("INSERT INTO recovery_photos(tenant_id, recovery_id, checkin_id, file, width, height, angle) "
               "VALUES (?,?,?,?,?,?,?)", tenant["id"], recovery["id"], cid, name, w, h, angle)
    if alert:
        from . import notify
        who = db.one("SELECT u.name, u.login FROM recoveries r JOIN users u ON u.id = r.client_id WHERE r.id = ?", recovery["id"])
        notify.send(tenant, ("🚨 СРОЧНО" if EMERGENCY & set(flags) else "⚠️ Тревожная отметка") +
                    f" в дневнике восстановления: {who['name']}, {who['login']}. Откройте панель → Восстановление.")
    return {"id": cid, "alert": alert, "emergency": bool(EMERGENCY & set(flags))}


def reply(db, checkin_id: int, recovery_id: int, user: dict, text: str) -> None:
    text = text.strip()
    if not text:
        raise RecoveryError("empty", "Пустой ответ")
    db.run("UPDATE recovery_checkins SET staff_reply = ?, staff_name = ?, replied_at = datetime('now'), "
           "client_unread = 1, alert_seen = 1 WHERE id = ? AND recovery_id = ?",
           text[:3000], user["name"], checkin_id, recovery_id)


def ratings(db, rid: int) -> list[dict]:
    return db.all("SELECT month, score, comment, created_at FROM outcome_ratings WHERE recovery_id = ? ORDER BY month", rid)


def rating_due(recovery: dict, done: list[dict], today_: date) -> int | None:
    """Самый поздний наступивший срок оценки, который пациент ещё не заполнил."""
    days = (today_ - date.fromisoformat(recovery["surgery_date"])).days
    rated = {r["month"] for r in done}
    due = [m for m, d in RATING_MONTHS.items() if days >= d and m not in rated]
    return max(due) if due else None


def rate(db, recovery: dict, tenant: dict, month: int, score: int, comment: str) -> None:
    if month not in RATING_MONTHS or not 1 <= score <= 10:
        raise RecoveryError("bad_value", "Неверная оценка")
    if (today(tenant) - date.fromisoformat(recovery["surgery_date"])).days < RATING_MONTHS[month]:
        raise RecoveryError("too_early", "Оценить можно позже")
    db.run("INSERT INTO outcome_ratings(recovery_id, month, score, comment) VALUES (?,?,?,?) "
           "ON CONFLICT(recovery_id, month) DO UPDATE SET score = excluded.score, comment = excluded.comment",
           recovery["id"], month, score, comment.strip()[:2000])


def remove(db, tenant: dict, rid: int) -> None:
    files = db.all("SELECT file FROM recovery_photos WHERE recovery_id = ?", rid)
    with db.tx():
        db.run("UPDATE implants SET recovery_id = NULL WHERE recovery_id = ?", rid)
        for t in ("recovery_photos", "recovery_milestones", "outcome_ratings", "recovery_checkins"):
            db.run(f"DELETE FROM {t} WHERE recovery_id = ?", rid)
        db.run("DELETE FROM recoveries WHERE id = ? AND tenant_id = ?", rid, tenant["id"])
    consult.delete_files(tenant, files)
