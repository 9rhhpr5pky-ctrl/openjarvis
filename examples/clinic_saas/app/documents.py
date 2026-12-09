"""Документы пациента: смета «под ключ» и электронное информированное согласие.

Смета: клиника составляет перечень (операция, анестезия, анализы, стационар,
бельё, контрольные осмотры), пациент видит итог без сюрпризов и принимает
её онлайн или задаёт вопрос.

Согласие: клиника отправляет текст, пациент читает и подписывает — вводит ФИО
и повторно пароль от кабинета. Сохраняются время, IP, браузер и SHA-256 текста:
подписанный документ нельзя изменить. Текст шаблона — пример; клинике нужно
утвердить его со своим юристом.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta

from . import consult
from .booking import now_local

SCHEMA = """
CREATE TABLE IF NOT EXISTS estimates (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id     INTEGER NOT NULL REFERENCES tenants(id),
    client_id     INTEGER NOT NULL REFERENCES users(id),
    doctor_id     INTEGER REFERENCES doctors(id),
    service_id    INTEGER REFERENCES services(id),
    title         TEXT NOT NULL,
    items         TEXT NOT NULL DEFAULT '[]',    -- [{title, qty, price}]
    total         INTEGER NOT NULL DEFAULT 0,
    valid_until   TEXT,
    notes         TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'draft', -- draft | sent | accepted | declined
    client_comment TEXT NOT NULL DEFAULT '',
    created_by    INTEGER REFERENCES users(id),
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at    TEXT NOT NULL DEFAULT (datetime('now')),
    decided_at    TEXT
);
CREATE INDEX IF NOT EXISTS ix_estimates_tenant ON estimates(tenant_id, status);

CREATE TABLE IF NOT EXISTS consents (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id     INTEGER NOT NULL REFERENCES tenants(id),
    client_id     INTEGER NOT NULL REFERENCES users(id),
    doctor_id     INTEGER REFERENCES doctors(id),
    service_id    INTEGER REFERENCES services(id),
    title         TEXT NOT NULL,
    body          TEXT NOT NULL,
    body_hash     TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'pending', -- pending | signed
    created_by    INTEGER REFERENCES users(id),
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    signed_at     TEXT,
    signed_name   TEXT,
    signed_ip     TEXT,
    signed_ua     TEXT
);
CREATE INDEX IF NOT EXISTS ix_consents_tenant ON consents(tenant_id, status);
"""

# Позиции сметы по умолчанию (демо-цены). Операция берётся из услуги.
DEFAULT_ITEMS = [
    ("Анестезия (общий наркоз / седация)", "Анестезия (жалпы наркоз / седация)", 80_000),
    ("Анализы и обследование перед операцией", "Отаға дейінгі талдаулар мен тексеру", 25_000),
    ("Стационар, 1 сутки", "Стационар, 1 тәулік", 40_000),
    ("Компрессионное бельё", "Компрессиялық іш киім", 30_000),
    ("Перевязки и контрольные осмотры", "Таңу және бақылау тексерулері", 0),
]
MAX_ITEMS = 40

CONSENT_TEMPLATE = {
    "ru": """Я, {patient}, добровольно даю информированное согласие на проведение операции «{procedure}» в клинике {clinic}. Оперирующий хирург — {doctor}.

1. Хирург в доступной форме рассказал мне о цели операции, её ходе, ожидаемом результате и о других возможных вариантах лечения, включая отказ от операции.
2. Я понимаю, что результат зависит в том числе от индивидуальных особенностей организма, и конкретный эстетический результат не может быть гарантирован.
3. Мне разъяснены возможные риски и осложнения: отёк, синяки, боль, кровотечение, инфекция, нарушение чувствительности, асимметрия, образование рубцов, реакции на анестезию, а также необходимость повторного вмешательства в редких случаях.
4. Я сообщил(а) достоверные сведения о своём здоровье, лекарствах, аллергиях и перенесённых операциях. Мне известно, что сокрытие сведений повышает риск осложнений.
5. Я обязуюсь выполнять рекомендации хирурга до и после операции, своевременно приходить на контрольные осмотры и сообщать в клинику о любом ухудшении самочувствия.
6. Я согласен(на) на проведение анестезии, а также на изменение объёма операции, если во время неё это потребуется для сохранения моего здоровья.
7. Я согласен(на) на фото- и видеофиксацию для медицинской документации. Использование фото в иных целях возможно только с моего отдельного согласия.
8. У меня была возможность задать вопросы, и я получил(а) на них понятные ответы.""",
    "kk": """Мен, {patient}, {clinic} клиникасында «{procedure}» отасын жүргізуге өз еркіммен ақпараттандырылған келісім беремін. Ота жасайтын хирург — {doctor}.

1. Хирург маған отаның мақсатын, барысын, күтілетін нәтижесін және басқа емдеу нұсқаларын, соның ішінде отадан бас тартуды түсінікті түрде айтып берді.
2. Нәтиже ағзаның жеке ерекшеліктеріне де байланысты екенін және нақты эстетикалық нәтижеге кепілдік берілмейтінін түсінемін.
3. Маған мүмкін болатын қауіптер мен асқынулар түсіндірілді: ісік, көгеру, ауырсыну, қан кету, инфекция, сезімталдықтың бұзылуы, асимметрия, тыртық пайда болуы, анестезияға реакция, сирек жағдайларда қайта араласу қажеттілігі.
4. Денсаулығым, дәрілерім, аллергиям және бұрынғы оталарым туралы шынайы мәлімет бердім. Мәліметті жасыру асқыну қаупін арттыратынын білемін.
5. Отаға дейін және кейін хирург ұсыныстарын орындауға, бақылау тексерулеріне уақытында келуге және әл-ауқатым нашарласа клиникаға хабарлауға міндеттенемін.
6. Анестезия жүргізуге, сондай-ақ денсаулығымды сақтау үшін қажет болса, ота барысында оның көлемін өзгертуге келісемін.
7. Медициналық құжаттама үшін фото және бейне түсіруге келісемін. Фотоны басқа мақсатта пайдалану тек менің жеке келісіміммен мүмкін.
8. Маған сұрақ қоюға мүмкіндік берілді және түсінікті жауаптар алдым.""",
}


class DocumentError(consult.ConsultError):
    pass


def ensure_schema(db) -> None:
    db.conn.executescript(SCHEMA)


def clean_items(items: list) -> tuple[list[dict], int]:
    out = []
    for it in (items or [])[:MAX_ITEMS]:
        title = str(it.get("title") or "").strip()[:200]
        if not title:
            continue
        try:
            qty = max(1, min(100, int(it.get("qty") or 1)))
            price = max(0, min(100_000_000, int(float(str(it.get("price") or 0).replace(" ", "")))))
        except (TypeError, ValueError):
            raise DocumentError("bad_item", f"Проверьте цену в строке «{title}»")
        out.append({"title": title, "qty": qty, "price": price})
    if not out:
        raise DocumentError("empty", "Добавьте хотя бы одну позицию")
    return out, sum(i["qty"] * i["price"] for i in out)


def default_items(service: dict | None, lang: str = "ru") -> list[dict]:
    items = []
    if service:
        name = (service.get("name_kk") if lang == "kk" else None) or service["name_ru"]
        items.append({"title": name, "qty": 1, "price": service["price_from"]})
    i = 1 if lang == "kk" else 0
    items += [{"title": x[i], "qty": 1, "price": x[2]} for x in DEFAULT_ITEMS]
    return items


def estimate_out(r: dict) -> dict:
    return {k: r[k] for k in ("id", "title", "total", "valid_until", "notes", "status", "client_comment",
                              "created_at", "updated_at", "decided_at", "service_id", "doctor_id")} | {
        "items": json.loads(r["items"])}


def consent_text(tenant: dict, *, patient: str, procedure: str, doctor: str, lang: str = "ru") -> str:
    clinic = tenant["settings"].get(f"brand_{lang}") or tenant["name"]
    return CONSENT_TEMPLATE["kk" if lang == "kk" else "ru"].format(
        patient=patient, procedure=procedure or "—", doctor=doctor or "—", clinic=clinic)


def text_hash(title: str, body: str) -> str:
    return hashlib.sha256(f"{title}\n\n{body}".encode()).hexdigest()


def consent_out(r: dict) -> dict:
    return {k: r[k] for k in ("id", "title", "body", "body_hash", "status", "created_at", "signed_at",
                              "signed_name", "signed_ip")}


def default_valid_until(tenant: dict) -> str:
    return (now_local(tenant).date() + timedelta(days=30)).isoformat()


def check_date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise DocumentError("bad_date", "Неверная дата")
