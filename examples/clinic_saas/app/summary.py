"""Сводка фото-консультации для хирурга.

Собирает в одно место то, что пациент написал в заявке и переписке, флажки из
анкеты здоровья, прошлые операции и импланты, а также замечания к качеству фото.
С ключом Claude API текст пишет AI; без ключа — аккуратная сводка по шаблону.

Важно: сводка НЕ ставит диагнозов и не даёт медицинских рекомендаций — только
структурирует сказанное пациентом. Фотографии во внешний AI не отправляются.
"""

from __future__ import annotations

import logging

from . import consult, medcard

log = logging.getLogger("clinic.summary")

QUALITY_RU = {"dark": "темно", "bright": "пересвет", "blurry": "нечётко", "small": "низкое разрешение"}
QUALITY_KK = {"dark": "қараңғы", "bright": "тым жарық", "blurry": "анық емес", "small": "сапасы төмен"}
ANGLE_RU = {"front": "анфас", "profile_left": "профиль слева", "profile_right": "профиль справа",
            "three_quarter": "3/4", "body": "тело"}

SYSTEM = """Ты помогаешь пластическому хирургу клиники быстро прочитать заявку на онлайн-консультацию.
Составь короткую сводку на русском языке строго по данным ниже.

Правила:
- Не ставь диагнозов, не оценивай показания и противопоказания, не предлагай лечение и не называй цены.
- Не выдумывай: если чего-то нет в данных, не пиши об этом.
- Флажки анкеты здоровья перечисли как «пациент указал: …» — без медицинских выводов.
- В конце — 2–4 уточняющих вопроса, которые хирург может задать пациенту (только про то, что пациент не уточнил).
- Формат: простой текст без Markdown, разделы «Запрос пациента», «Из анкеты и истории», «Фото», «Уточнить у пациента».
- Не больше 170 слов."""


def facts(db, tenant: dict, c: dict) -> dict:
    msgs = consult.messages(db, c["id"])
    client_text = [m["text"] for m in msgs if m["author"] == "client"]
    photos = consult.photos(db, c["id"])
    health = medcard.load_health(db, tenant, c["client_id"]) if c["client_id"] else None
    flags = [medcard.FLAG_TEXT[f][0] for f in (health or {}).get("flags", []) if f in medcard.FLAG_TEXT]
    answers = (health or {}).get("answers", {})
    past = db.all("SELECT r.surgery_date, s.name_ru AS service FROM recoveries r LEFT JOIN services s ON s.id = r.service_id "
                  "WHERE r.tenant_id = ? AND r.client_id = ? ORDER BY r.surgery_date", tenant["id"], c["client_id"]) if c["client_id"] else []
    implants = medcard.implants_of(db, tenant, c["client_id"]) if c["client_id"] else []
    return {
        "service": c.get("service_name_ru") or "",
        "doctor": c.get("doctor_name_ru") or "",
        "request": client_text[0] if client_text else "",
        "followups": client_text[1:],
        "health_filled": bool(health),
        "flags": flags,
        "allergies": answers.get("allergies", ""),
        "medications": answers.get("medications", ""),
        "prev_surgeries": answers.get("prev_surgeries", ""),
        "clinic_surgeries": [f"{r['service'] or 'операция'} ({r['surgery_date']})" for r in past],
        "implants": [f"{i['kind']} {i['manufacturer']} {i['size']}".strip() for i in implants],
        "photos": len(photos),
        "angles": sorted({ANGLE_RU[p["angle"]] for p in photos if p["angle"] in ANGLE_RU}),
        "photo_issues": [f"фото {n}: " + ", ".join(QUALITY_RU[q] for q in p["quality"].split(",") if q in QUALITY_RU)
                         for n, p in enumerate(photos, 1) if p["quality"]],
    }


def _facts_text(f: dict) -> str:
    lines = [f"Услуга из заявки: {f['service'] or 'не выбрана'}"]
    lines.append(f"Текст заявки пациента: {f['request'] or '—'}")
    for t in f["followups"]:
        lines.append(f"Позже пациент написал: {t}")
    if f["health_filled"]:
        lines.append("Анкета здоровья: " + ("; ".join(f["flags"]) if f["flags"] else "особых отметок нет"))
        for k, label in (("allergies", "Аллергии"), ("medications", "Лекарства"), ("prev_surgeries", "Прошлые операции (со слов)")):
            if f[k]:
                lines.append(f"{label}: {f[k]}")
    else:
        lines.append("Анкета здоровья: не заполнена")
    if f["clinic_surgeries"]:
        lines.append("Операции в нашей клинике: " + "; ".join(f["clinic_surgeries"]))
    if f["implants"]:
        lines.append("Импланты: " + "; ".join(f["implants"]))
    lines.append(f"Фото: {f['photos']}" + (f" (ракурсы: {', '.join(f['angles'])})" if f["angles"] else ""))
    if f["photo_issues"]:
        lines.append("Замечания к фото: " + "; ".join(f["photo_issues"]))
    return "\n".join(lines)


def basic(f: dict) -> str:
    """Сводка без AI — по шаблону."""
    out = ["Запрос пациента", f"{f['service'] or 'Услуга не выбрана'}. {f['request']}".strip()]
    if f["followups"]:
        out.append("Дополнения: " + " / ".join(f["followups"]))
    out += ["", "Из анкеты и истории"]
    if f["health_filled"]:
        out.append("Пациент указал: " + (", ".join(f["flags"]) if f["flags"] else "особых отметок нет") + ".")
        for k, label in (("allergies", "Аллергии"), ("medications", "Лекарства"), ("prev_surgeries", "Прошлые операции")):
            if f[k]:
                out.append(f"{label}: {f[k]}")
    else:
        out.append("Анкета здоровья не заполнена.")
    if f["clinic_surgeries"]:
        out.append("В клинике: " + "; ".join(f["clinic_surgeries"]))
    if f["implants"]:
        out.append("Импланты: " + "; ".join(f["implants"]))
    out += ["", "Фото", f"{f['photos']} шт." + (f" Ракурсы: {', '.join(f['angles'])}." if f["angles"] else " Ракурсы не отмечены.")]
    if f["photo_issues"]:
        out.append("Проверьте: " + "; ".join(f["photo_issues"]))
    ask = []
    if not f["health_filled"]:
        ask.append("Попросить заполнить анкету здоровья в кабинете.")
    if f["photo_issues"]:
        ask.append("Попросить переснять нечёткие/тёмные фото при дневном свете.")
    if f["photos"] and len(f["angles"]) < 2:
        ask.append("Попросить фото в разных ракурсах (анфас, профиль).")
    if ask:
        out += ["", "Уточнить у пациента"] + [f"• {a}" for a in ask]
    return "\n".join(out)


def make(db, tenant: dict, c: dict, client=None) -> dict:
    f = facts(db, tenant, c)
    if client is not None:
        try:
            from .assistant import MODEL
            r = client.messages.create(model=MODEL, max_tokens=1500, system=SYSTEM,
                                       messages=[{"role": "user", "content": _facts_text(f)}])
            text = "".join(b.text for b in r.content if b.type == "text").strip()
            if text and r.stop_reason != "refusal":
                return {"mode": "ai", "text": text, "photo_issues": f["photo_issues"]}
        except Exception as e:
            log.error("SUMMARY AI ERROR: %s: %s", type(e).__name__, e)
    return {"mode": "basic", "text": basic(f), "photo_issues": f["photo_issues"]}
