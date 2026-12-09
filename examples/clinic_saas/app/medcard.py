"""Медкарта пациента: анкета здоровья и паспорт импланта.

Анкета здоровья хранится зашифрованной (тот же ключ, что и для фото).
Хирургу показываются «флажки» — то, на что стоит обратить внимание до операции
(курение, препараты, разжижающие кровь, свёртываемость и т. п.). Это подсказка,
а не диагноз: решение принимает врач на консультации.
"""

from __future__ import annotations

import json

from . import consult

SCHEMA = """
CREATE TABLE IF NOT EXISTS health_forms (
    tenant_id   INTEGER NOT NULL REFERENCES tenants(id),
    client_id   INTEGER NOT NULL REFERENCES users(id),
    data        BLOB NOT NULL,                 -- зашифрованный JSON
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (tenant_id, client_id)
);

CREATE TABLE IF NOT EXISTS implants (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id     INTEGER NOT NULL REFERENCES tenants(id),
    client_id     INTEGER NOT NULL REFERENCES users(id),
    recovery_id   INTEGER REFERENCES recoveries(id),
    doctor_id     INTEGER REFERENCES doctors(id),
    surgery_date  TEXT NOT NULL,
    kind          TEXT NOT NULL,                -- что за изделие
    manufacturer  TEXT NOT NULL,
    model         TEXT NOT NULL DEFAULT '',
    size          TEXT NOT NULL DEFAULT '',
    side          TEXT NOT NULL DEFAULT '',     -- left | right | ''
    serial        TEXT NOT NULL DEFAULT '',     -- серийный номер / партия (LOT)
    notes         TEXT NOT NULL DEFAULT '',
    created_by    INTEGER REFERENCES users(id),
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_implants_tenant ON implants(tenant_id);
CREATE INDEX IF NOT EXISTS ix_implants_client ON implants(client_id);
"""

# Вопросы анкеты: (код, тип, ru, kk, варианты [(код, ru, kk)]).
CONDITIONS = [
    ("diabetes", "Сахарный диабет", "Қант диабеті"),
    ("hypertension", "Повышенное давление", "Қан қысымының жоғарылауы"),
    ("heart", "Болезни сердца", "Жүрек аурулары"),
    ("thyroid", "Болезни щитовидной железы", "Қалқанша без аурулары"),
    ("clotting", "Нарушение свёртываемости крови, тромбозы", "Қанның ұюының бұзылуы, тромбоз"),
    ("keloid", "Склонность к грубым (келоидным) рубцам", "Келоидты тыртықтарға бейімділік"),
    ("asthma", "Бронхиальная астма", "Бронх демікпесі"),
]
CHOICES = {
    "smoking": [("no", "Не курю", "Шекпеймін"), ("yes", "Курю (в т. ч. вейп)", "Шегемін (вейп те)"),
                ("quit", "Бросил(а)", "Тастадым")],
    "anticoagulants": [("no", "Нет", "Жоқ"), ("yes", "Да", "Иә")],
    "pregnancy": [("no", "Нет", "Жоқ"), ("yes", "Беременность", "Жүктілік"),
                  ("breastfeeding", "Кормлю грудью", "Емізіп жүрмін"), ("na", "Не применимо", "Қатысты емес")],
}
TEXTS = ["medications", "allergies", "prev_surgeries", "other"]
LABELS = {
    "conditions": ("Есть ли у вас", "Сізде бар ма"),
    "smoking": ("Курение", "Темекі шегу"),
    "anticoagulants": ("Принимаете препараты, разжижающие кровь (аспирин, варфарин и др.)?",
                       "Қанды сұйылтатын дәрілер (аспирин, варфарин т.б.) қабылдайсыз ба?"),
    "pregnancy": ("Беременность или кормление грудью", "Жүктілік немесе емізу"),
    "medications": ("Какие лекарства принимаете постоянно", "Тұрақты қабылдайтын дәрілер"),
    "allergies": ("Аллергия (лекарства, латекс, продукты)", "Аллергия (дәрі, латекс, тағам)"),
    "prev_surgeries": ("Операции и наркоз раньше", "Бұрынғы оталар мен наркоз"),
    "other": ("Что ещё важно знать хирургу", "Хирургке тағы не білу маңызды"),
    "height": ("Рост, см", "Бойы, см"),
    "weight": ("Вес, кг", "Салмағы, кг"),
}
FLAG_TEXT = {
    "smoking": ("Курит", "Шегеді"),
    "anticoagulants": ("Препараты, разжижающие кровь", "Қанды сұйылтатын дәрілер"),
    "clotting": ("Нарушение свёртываемости / тромбозы", "Қан ұюының бұзылуы"),
    "diabetes": ("Диабет", "Диабет"),
    "keloid": ("Склонность к келоидным рубцам", "Келоидты тыртықтар"),
    "heart": ("Болезни сердца", "Жүрек аурулары"),
    "pregnancy": ("Беременность / кормление", "Жүктілік / емізу"),
    "bmi": ("Индекс массы тела ≥ 30", "Дене салмағының индексі ≥ 30"),
    "allergy": ("Есть аллергия", "Аллергия бар"),
}


class MedcardError(consult.ConsultError):
    pass


def ensure_schema(db) -> None:
    db.conn.executescript(SCHEMA)


def form_definition(lang: str) -> dict:
    i = 1 if lang == "kk" else 0
    return {
        "labels": {k: v[i] for k, v in LABELS.items()},
        "conditions": [{"code": c, "label": c_[i]} for c, *c_ in CONDITIONS],
        "choices": {k: [{"code": c, "label": x[i]} for c, *x in v] for k, v in CHOICES.items()},
        "texts": TEXTS,
    }


def clean(answers: dict) -> dict:
    """Оставляет только известные поля в допустимых значениях."""
    out: dict = {"conditions": [c for c, *_ in CONDITIONS if c in (answers.get("conditions") or [])]}
    for k, opts in CHOICES.items():
        v = answers.get(k)
        out[k] = v if v in {c for c, *_ in opts} else ""
    for k in TEXTS:
        out[k] = str(answers.get(k) or "").strip()[:1000]
    for k, lo, hi in (("height", 100, 230), ("weight", 30, 250)):
        try:
            v = float(str(answers.get(k) or "").replace(",", "."))
            out[k] = round(v, 1) if lo <= v <= hi else None
        except ValueError:
            out[k] = None
    return out


def flags(a: dict) -> list[str]:
    f = []
    if a.get("smoking") == "yes":
        f.append("smoking")
    if a.get("anticoagulants") == "yes":
        f.append("anticoagulants")
    f += [c for c in ("clotting", "diabetes", "keloid", "heart") if c in a.get("conditions", [])]
    if a.get("pregnancy") in ("yes", "breastfeeding"):
        f.append("pregnancy")
    if a.get("height") and a.get("weight") and a["weight"] / (a["height"] / 100) ** 2 >= 30:
        f.append("bmi")
    if a.get("allergies"):
        f.append("allergy")
    return f


def _aad(tenant: dict, client_id: int) -> bytes:
    return f"health:{tenant['id']}:{client_id}".encode()


def save_health(db, tenant: dict, client_id: int, answers: dict) -> dict:
    data = clean(answers)
    blob = consult._encrypt(json.dumps(data, ensure_ascii=False).encode(), _aad(tenant, client_id))
    db.run("INSERT INTO health_forms(tenant_id, client_id, data) VALUES (?,?,?) ON CONFLICT(tenant_id, client_id) "
           "DO UPDATE SET data = excluded.data, updated_at = datetime('now')", tenant["id"], client_id, blob)
    return data


def load_health(db, tenant: dict, client_id: int) -> dict | None:
    row = db.one("SELECT data, updated_at FROM health_forms WHERE tenant_id = ? AND client_id = ?",
                 tenant["id"], client_id)
    if not row:
        return None
    data = json.loads(consult._decrypt(row["data"], _aad(tenant, client_id)))
    return {"answers": data, "flags": flags(data), "updated_at": row["updated_at"]}


def health_summary(db, tenant: dict, client_id: int, lang: str) -> dict | None:
    """Для панели: ответы с подписями + флажки."""
    h = load_health(db, tenant, client_id)
    if not h:
        return None
    i = 1 if lang == "kk" else 0
    a = h["answers"]
    cond = {c: x[i] for c, *x in CONDITIONS}
    choice = {k: {c: x[i] for c, *x in v} for k, v in CHOICES.items()}
    rows = []
    if a["conditions"]:
        rows.append((LABELS["conditions"][i], ", ".join(cond[c] for c in a["conditions"])))
    for k in CHOICES:
        if a.get(k):
            rows.append((LABELS[k][i], choice[k][a[k]]))
    for k in TEXTS:
        if a.get(k):
            rows.append((LABELS[k][i], a[k]))
    if a.get("height") and a.get("weight"):
        bmi = a["weight"] / (a["height"] / 100) ** 2
        rows.append((f"{LABELS['height'][i]} / {LABELS['weight'][i]}", f"{a['height']:g} / {a['weight']:g} · ИМТ {bmi:.1f}"))
    return {"flags": [FLAG_TEXT[f][i] for f in h["flags"]], "rows": [{"label": l, "value": v} for l, v in rows],
            "updated_at": h["updated_at"]}


# --- Импланты -----------------------------------------------------------------------

IMPLANT_FIELDS = ("kind", "manufacturer", "model", "size", "side", "serial", "notes", "surgery_date")


def implant_out(r: dict, lang: str = "ru") -> dict:
    out = {k: r[k] for k in ("id", *IMPLANT_FIELDS, "recovery_id", "doctor_id", "created_at")}
    out["doctor"] = (r.get("doctor_name_kk") if lang == "kk" else None) or r.get("doctor_name_ru") or ""
    if "client_name" in r:
        out |= {"client_name": r["client_name"], "client_phone": r["client_phone"]}
    return out


def implants_of(db, tenant: dict, client_id: int) -> list[dict]:
    return db.all("SELECT i.*, d.name_ru AS doctor_name_ru, d.name_kk AS doctor_name_kk FROM implants i "
                  "LEFT JOIN doctors d ON d.id = i.doctor_id WHERE i.tenant_id = ? AND i.client_id = ? "
                  "ORDER BY i.surgery_date DESC, i.id", tenant["id"], client_id)
