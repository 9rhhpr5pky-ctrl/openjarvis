"""Ядро самопроверки налоговых рисков для компаний и ИП Казахстана.

Без внешних зависимостей: SQLite + стандартная библиотека.

Что умеет:
- импорт банковских выписок (формат 1CClientBankExchange, CSV, Excel);
- импорт журнала ЭСФ и выписки из лицевого счёта КНП и сверка
  «банк — ЭСФ — лицевой счёт — декларация» (модуль ``kgd``);
- проверка контрольного разряда БИН/ИИН;
- классификация платежей (выручка, поставщики, зарплата, налоги, займы…);
- правила поиска налоговых рисков с объяснением и рекомендацией;
- оценка налога по упрощённой декларации, порогов НДС и упрощёнки,
  расхождения с декларацией и пени.

Ставки и пороги — в ``DEFAULT_LAW``; их можно поменять в настройках.
Это ориентир для самопроверки, а не замена консультации налогового
специалиста и учётных регистров.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import re
import sqlite3
import threading
from collections import defaultdict
from datetime import date, datetime

# --------------------------------------------------------------------------
# Параметры законодательства (по умолчанию — для 2026 года).
# ПРОВЕРЯЙТЕ актуальность: значения меняются законами о бюджете и поправками
# в Налоговый кодекс РК. Все поля редактируются в разделе «Настройки».
# --------------------------------------------------------------------------
DEFAULT_LAW = {
    "mrp": 4325,                    # МРП, тенге (закон о республиканском бюджете)
    "nbrk_base_rate": 16.25,        # базовая ставка НБРК, % годовых (на осень 2026)
    "penalty_multiplier": 1.25,     # пеня = недоимка × 1,25 × базовая ставка / 365 × дни
    "vat_rate": 16.0,               # ставка НДС, %
    "vat_threshold_mrp": 10000,     # порог обязательной постановки на учёт по НДС, МРП/год
    "simplified_rate": 4.0,         # ставка по упрощённой декларации, % (маслихат может менять)
    "simplified_limit_mrp": 600000,  # предельный доход для упрощённой декларации, МРП/год
    "cit_rate": 20.0,               # КПН, %
    "cash_limit_mrp": 1000,         # сделка свыше этого — только безналично (иначе не на вычет)
    "fine_percent": 0.0,            # штраф за занижение (ст. 278 КоАП РК), %; 0 — не считать
}

REGIMES = {
    "simplified": "СНР на основе упрощённой декларации",
    "general": "Общеустановленный режим",
    "other": "Другой специальный режим",
}
ENTITY_TYPES = {"too": "ТОО / юридическое лицо", "ip": "ИП"}

CATEGORIES = {
    "revenue": "Выручка",
    "supplier": "Поставщики",
    "salary": "Зарплата",
    "tax": "Налоги и взносы",
    "cash": "Наличные / подотчёт",
    "loan": "Займы",
    "refund": "Возвраты",
    "own": "Свои счета",
    "dividend": "Дивиденды",
    "bank_fee": "Комиссии банка",
    "other": "Прочее",
}
# Что не считается доходом при оценке налоговой базы.
NON_INCOME = {"loan", "refund", "own", "dividend", "other", "tax", "cash", "salary",
              "supplier", "bank_fee"}

# Правила классификации по назначению платежа (порядок важен).
_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("own", ("собственных средств", "между своими счетами", "между счетами")),
    ("loan", ("займ", "заем", "заём", "кредит", "финансовая помощь", "фин. помощ")),
    ("refund", ("возврат",)),
    ("dividend", ("дивиденд",)),
    ("tax", ("налог", "ипн", "кпн", "пенсионн", "опв", "социальн", "осмс",
             "восмс", "бюджет", "пеня", "пени", "штраф")),
    ("salary", ("заработн", "зарплат", "з/п", "аванс по з", "отпускн", "оплата труда")),
    ("cash", ("наличн", "подотчет", "подотчёт", "под отчет", "под отчёт", "банкомат")),
    ("bank_fee", ("комисси", "обслуживание счета", "обслуживание счёта")),
]
# Платёж «с НДС» в назначении.
_VAT_IN_PURPOSE = re.compile(r"(в\s*т\.?\s*ч\.?|включая|в том числе)\s*ндс", re.I)
_NO_VAT = re.compile(r"без\s*ндс|ндс\s*не\s*облага", re.I)
_DOC_REF = re.compile(r"(№|n\s*\d|\bдог|\bсчет|\bсчёт|\bакт|\bсф\b|\bэсф|\bнакладн|"
                      r"\bконтракт|\d{1,2}\.\d{1,2}\.\d{2,4})", re.I)
_SERVICES = re.compile(r"услуг|работ|вознагражд|гонорар|консульт|договор\s*гпх|подряд", re.I)


class AuditError(ValueError):
    """Ошибка ввода, понятная пользователю."""


# ------------------------------------------------------------------ БИН / ИИН
def check_bin_iin(value: str) -> bool:
    """Проверка 12-значного БИН/ИИН по контрольному разряду."""
    if not value or not re.fullmatch(r"\d{12}", value):
        return False
    d = [int(c) for c in value]
    for weights in (range(1, 12), (3, 4, 5, 6, 7, 8, 9, 10, 11, 1, 2)):
        control = sum(a * b for a, b in zip(d[:11], weights)) % 11
        if control != 10:
            return control == d[11]
    return False


def make_id(prefix11: str) -> str:
    """Дописать контрольный разряд к 11 цифрам (для демо и тестов)."""
    for n in range(10):
        p = prefix11[:10] + str((int(prefix11[10]) + n) % 10)
        for d in "0123456789":
            if check_bin_iin(p + d):
                return p + d
    raise ValueError(prefix11)


def id_kind(value: str) -> str:
    """'bin' — юридическое лицо, 'iin' — физическое лицо/ИП, '' — неизвестно.

    В БИН пятая цифра — тип (4 — резидент, 5 — нерезидент, 6 — ИП(С)),
    в ИИН седьмая цифра — век и пол (1–6), а первые шесть — дата рождения.
    """
    if not value or not re.fullmatch(r"\d{12}", value):
        return ""
    if value[4] in "456":
        return "bin"
    if value[6] in "123456":
        return "iin"
    return ""


def _norm_id(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")[:12]


# -------------------------------------------------------------- разбор сумм
def parse_amount(text) -> float:
    if isinstance(text, (int, float)):
        return float(text)
    s = str(text or "").replace("\xa0", "").replace(" ", "").replace("₸", "")
    s = s.replace("тг", "").replace("KZT", "")
    if "," in s and "." in s:
        s = s.replace(",", "")
    s = s.replace(",", ".")
    if not s or s in "-+":
        return 0.0
    try:
        return float(s)
    except ValueError:
        raise AuditError(f"Не удалось прочитать сумму: {text!r}") from None


def parse_date(text: str) -> str:
    s = (text or "").strip()
    if re.fullmatch(r"\d{5}(\.\d+)?", s):  # дата из Excel: число дней с 30.12.1899
        return date.fromordinal(date(1899, 12, 30).toordinal() + int(float(s))).isoformat()
    s = s[:10]
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    raise AuditError(f"Не удалось прочитать дату: {text!r}")


def decode_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1251"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace")


def classify(direction: str, purpose: str, knp: str = "") -> tuple[str, str]:
    """Категория платежа и источник ('rule' — по ключевому слову, 'default')."""
    p = (purpose or "").lower()
    p = _VAT_IN_PURPOSE.sub(" ", p)  # «в т.ч. НДС» — не признак налогового платежа
    for cat, words in _KEYWORDS:
        if cat in ("tax", "salary", "cash", "bank_fee") and direction == "in":
            continue  # это бывают только списания; поступление «возврат налога» — refund
        if any(w in p for w in words):
            return cat, "rule"
    knp = (knp or "").strip()
    # КНП 9xx — платежи в бюджет; 010/012/017/019/121/122 — обязательные взносы.
    if knp.startswith("9") or knp in {"010", "012", "017", "019", "121", "122"}:
        return "tax", "rule"
    return ("revenue" if direction == "in" else "supplier"), "default"


# ------------------------------------------------------------ импорт выписок
def _pick(doc: dict, *keys: str) -> str:
    for k in keys:
        if doc.get(k):
            return doc[k].strip()
    return ""


def parse_1c(text: str, own_id: str = "") -> list[dict]:
    """Разбор файла обмена с клиент-банком (1CClientBankExchange)."""
    if "1CClientBankExchange" not in text[:200]:
        raise AuditError("Это не файл 1CClientBankExchange")
    own_id = _norm_id(own_id)
    own_accounts: set[str] = set()
    docs, cur = [], None
    for line in text.splitlines():
        line = line.strip()
        if not line or "=" not in line and line != "КонецДокумента":
            continue
        if line.startswith("СекцияДокумент"):
            cur = {}
            continue
        if line == "КонецДокумента":
            if cur is not None:
                docs.append(cur)
            cur = None
            continue
        key, _, val = line.partition("=")
        if cur is None:
            if key in ("РасчСчет", "ИИК"):
                own_accounts.add(val.strip())
        else:
            cur[key] = val

    id_keys = ("БИН_ИИН", "БИН", "ИИН", "ИНН", "РНН")
    rows = []
    for d in docs:
        payer_id = _norm_id(_pick(d, *("Плательщик" + k for k in id_keys)))
        recv_id = _norm_id(_pick(d, *("Получатель" + k for k in id_keys)))
        payer_acc = _pick(d, "ПлательщикСчет", "ПлательщикИИК")
        recv_acc = _pick(d, "ПолучательСчет", "ПолучательИИК")
        payer = _pick(d, "Плательщик1", "Плательщик")
        recv = _pick(d, "Получатель1", "Получатель")
        if own_id and payer_id == own_id and recv_id == own_id:
            direction = "own"
        elif (own_id and recv_id == own_id) or recv_acc in own_accounts:
            direction = "in"
        elif (own_id and payer_id == own_id) or payer_acc in own_accounts:
            direction = "out"
        elif d.get("ДатаПоступило"):
            direction = "in"
        elif d.get("ДатаСписано"):
            direction = "out"
        else:
            continue
        if direction == "own":
            cp, cp_id, direction = recv, recv_id, "out"
        elif direction == "in":
            cp, cp_id = payer, payer_id
        else:
            cp, cp_id = recv, recv_id
        rows.append({
            "date": parse_date(_pick(d, "Дата", "ДатаПоступило", "ДатаСписано")),
            "amount": abs(parse_amount(d.get("Сумма"))),
            "direction": direction,
            "counterparty": cp,
            "cp_id": cp_id,
            "purpose": _pick(d, "НазначениеПлатежа", "НазначениеПлатежа1"),
            "knp": _pick(d, "КНП", "КодНазначенияПлатежа"),
            "doc_no": _pick(d, "Номер"),
        })
    return rows


_CSV_COLUMNS = {
    "date": ("дата", "дата операции", "дата документа", "date"),
    "amount": ("сумма", "amount"),
    "debit": ("дебет", "списание", "расход", "списано", "исходящий"),
    "credit": ("кредит", "поступление", "приход", "зачислено", "входящий"),
    "direction": ("направление", "тип", "вид операции"),
    "counterparty": ("контрагент", "корреспондент", "наименование контрагента",
                     "получатель/плательщик", "counterparty"),
    "cp_id": ("бин", "иин", "бин/иин", "бин контрагента", "иин/бин", "инн"),
    "purpose": ("назначение", "назначение платежа", "описание", "purpose"),
    "knp": ("кнп", "код назначения платежа"),
    "doc_no": ("номер", "№", "номер документа"),
}


def parse_csv(text: str) -> list[dict]:
    """CSV/таблица из Excel: колонки распознаются по названию."""
    sample = text[:4096]
    delim = ";" if sample.count(";") >= sample.count(",") else ","
    if sample.count("\t") > max(sample.count(";"), sample.count(",")):
        delim = "\t"
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    header = None
    idx: dict[str, int] = {}
    rows = []
    for raw in reader:
        cells = [c.strip() for c in raw]
        if header is None:
            low = [c.lower() for c in cells]
            for field, names in _CSV_COLUMNS.items():
                for i, c in enumerate(low):
                    if c in names and field not in idx:
                        idx[field] = i
            if "date" in idx and ("amount" in idx or "debit" in idx or "credit" in idx):
                header = cells
            else:
                idx = {}
            continue
        if not any(cells):
            continue

        def get(f):
            i = idx.get(f)
            return cells[i] if i is not None and i < len(cells) else ""

        if "debit" in idx or "credit" in idx:
            out_amt, in_amt = parse_amount(get("debit")), parse_amount(get("credit"))
            if in_amt:
                direction, amount = "in", in_amt
            elif out_amt:
                direction, amount = "out", out_amt
            else:
                continue
        else:
            amount = parse_amount(get("amount"))
            d = get("direction").lower()
            if d:
                direction = "in" if d[:1] in ("в", "п", "+", "i", "к") and not d.startswith(
                    ("вы", "сп")) else "out"
            else:
                direction = "in" if amount > 0 else "out"
            amount = abs(amount)
        if not amount:
            continue
        rows.append({
            "date": parse_date(get("date")),
            "amount": amount,
            "direction": direction,
            "counterparty": get("counterparty"),
            "cp_id": _norm_id(get("cp_id")),
            "purpose": get("purpose"),
            "knp": get("knp"),
            "doc_no": get("doc_no"),
        })
    if header is None:
        raise AuditError("Не найдена строка заголовка: нужны колонки «Дата» и «Сумма» "
                         "(или «Поступление»/«Списание»)")
    return rows


def _b64(content_b64: str) -> bytes:
    try:
        raw = base64.b64decode(content_b64 or "", validate=True)
    except ValueError:
        raise AuditError("Файл повреждён") from None
    if not raw:
        raise AuditError("Пустой файл")
    if len(raw) > 30 * 1024 * 1024:
        raise AuditError("Файл больше 30 МБ")
    return raw


def parse_statement(raw: bytes, own_id: str = "") -> list[dict]:
    if raw[:2] == b"PK":  # выписка в Excel (.xlsx)
        import kgd
        buf = io.StringIO()
        csv.writer(buf, delimiter=";").writerows(kgd.read_xlsx(raw))
        return parse_csv(buf.getvalue())
    text = decode_bytes(raw)
    if "1CClientBankExchange" in text[:200]:
        return parse_1c(text, own_id)
    return parse_csv(text)


# ------------------------------------------------------------------ хранилище
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    bin TEXT NOT NULL DEFAULT '',
    entity_type TEXT NOT NULL DEFAULT 'too',
    regime TEXT NOT NULL DEFAULT 'simplified',
    vat_payer INTEGER NOT NULL DEFAULT 0,
    simplified_rate REAL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    amount REAL NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    counterparty TEXT NOT NULL DEFAULT '',
    cp_id TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL DEFAULT '',
    knp TEXT NOT NULL DEFAULT '',
    doc_no TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL,
    category_source TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    UNIQUE (company_id, fingerprint)
);
CREATE INDEX IF NOT EXISTS tx_company_date ON transactions(company_id, date);
CREATE TABLE IF NOT EXISTS declarations (
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    year INTEGER NOT NULL,
    declared_income REAL,
    declared_tax REAL,
    paid_tax REAL,
    due_date TEXT,
    PRIMARY KEY (company_id, year)
);
CREATE TABLE IF NOT EXISTS watchlist (
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    cp_id TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (company_id, cp_id)
);
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    reg_no TEXT NOT NULL DEFAULT '',
    num TEXT NOT NULL DEFAULT '',
    date TEXT NOT NULL,
    turnover_date TEXT NOT NULL,
    cp_id TEXT NOT NULL DEFAULT '',
    counterparty TEXT NOT NULL DEFAULT '',
    total REAL NOT NULL,
    vat REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'ordinary',
    key TEXT NOT NULL,
    UNIQUE (company_id, key)
);
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    kbk TEXT NOT NULL DEFAULT '',
    tax_name TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    amount REAL NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    fingerprint TEXT NOT NULL,
    UNIQUE (company_id, fingerprint)
);
CREATE TABLE IF NOT EXISTS ai_reports (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    year INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    provider TEXT NOT NULL,
    text TEXT NOT NULL
);
"""

DEFAULT_SETTINGS = {
    "llm_provider": "none",          # none | openai | anthropic
    "llm_base_url": "http://localhost:11434/v1",
    "llm_model": "qwen3:8b",
    "anthropic_model": "claude-opus-5-5",
    "llm_mask": "1",                 # маскировать названия и БИН перед отправкой в облако
}


class Auditor:
    def __init__(self, path: str = "taxaudit.db"):
        self.path = path
        self._lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    # ------------------------------------------------------------- настройки
    def settings(self) -> dict:
        rows = dict(self.db.execute("SELECT key, value FROM settings").fetchall())
        out = dict(DEFAULT_SETTINGS)
        out.update({k: v for k, v in rows.items() if not k.startswith("law.")})
        law = dict(DEFAULT_LAW)
        for k, v in rows.items():
            if k.startswith("law.") and k[4:] in DEFAULT_LAW:
                law[k[4:]] = float(v)
        out["law"] = law
        return out

    def save_settings(self, data: dict) -> dict:
        with self._lock, self.db:
            for k in DEFAULT_SETTINGS:
                if k in data:
                    v = data[k]
                    if k == "llm_provider" and v not in ("none", "openai", "anthropic"):
                        raise AuditError("Неизвестный ИИ-провайдер")
                    if k == "llm_mask":
                        v = "1" if v in (True, "1", 1, "true") else "0"
                    self.db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)",
                                    (k, str(v).strip()))
            for k, v in (data.get("law") or {}).items():
                if k not in DEFAULT_LAW:
                    continue
                try:
                    num = float(v)
                except (TypeError, ValueError):
                    raise AuditError(f"Параметр {k}: нужно число") from None
                if num < 0:
                    raise AuditError(f"Параметр {k}: не может быть отрицательным")
                self.db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)",
                                ("law." + k, str(num)))
        return self.settings()

    # -------------------------------------------------------------- компании
    def list_companies(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT c.*, (SELECT COUNT(*) FROM transactions t WHERE t.company_id = c.id) "
            "AS tx_count FROM companies c ORDER BY c.name")]

    def company(self, company_id) -> dict:
        row = self.db.execute("SELECT * FROM companies WHERE id = ?",
                              (int(company_id or 0),)).fetchone()
        if not row:
            raise AuditError("Компания не найдена")
        return dict(row)

    def save_company(self, data: dict) -> dict:
        name = (data.get("name") or "").strip()
        if not name:
            raise AuditError("Укажите название")
        bin_ = _norm_id(data.get("bin"))
        if bin_ and not check_bin_iin(bin_):
            raise AuditError("БИН/ИИН не прошёл проверку контрольного разряда")
        entity = data.get("entity_type", "too")
        regime = data.get("regime", "simplified")
        if entity not in ENTITY_TYPES or regime not in REGIMES:
            raise AuditError("Неверный тип лица или режим")
        rate = data.get("simplified_rate")
        rate = float(rate) if rate not in (None, "") else None
        vals = (name, bin_, entity, regime, 1 if data.get("vat_payer") else 0, rate)
        with self._lock, self.db:
            if data.get("id"):
                self.company(data["id"])
                self.db.execute(
                    "UPDATE companies SET name=?, bin=?, entity_type=?, regime=?, vat_payer=?, "
                    "simplified_rate=? WHERE id=?", (*vals, int(data["id"])))
                cid = int(data["id"])
            else:
                cid = self.db.execute(
                    "INSERT INTO companies (name, bin, entity_type, regime, vat_payer, "
                    "simplified_rate, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (*vals, datetime.now().isoformat(timespec="seconds"))).lastrowid
        return self.company(cid)

    def load_demo(self, year: int) -> dict:
        """Демо-компания: выписка, ЭСФ, лицевой счёт, декларация, список."""
        import kgd
        comp = self.save_company({"name": "ТОО «Демо Казахстан»", "bin": make_id("05054000111"),
                                  "entity_type": "too", "regime": "simplified"})
        res = self.import_rows(comp["id"], demo_rows(year))
        self.import_esf_items(comp["id"], kgd.demo_invoices(comp["bin"], year))
        self.import_ledger_rows(comp["id"], kgd.demo_ledger(year))
        self.save_declaration(comp["id"], year, {
            "declared_income": 40_000_000, "declared_tax": 1_600_000,
            "paid_tax": 1_600_000, "due_date": f"{year}-03-25"})
        self.set_watchlist(comp["id"], make_id("08054000321") + " бездействующий (пример)")
        return {"company": comp, **res}

    def delete_company(self, company_id) -> None:
        with self._lock, self.db:
            self.db.execute("DELETE FROM companies WHERE id = ?", (int(company_id),))

    # -------------------------------------------------------------- операции
    def import_rows(self, company_id, rows: list[dict]) -> dict:
        self.company(company_id)
        added = skipped = 0
        with self._lock, self.db:
            for r in rows:
                fp = hashlib.sha1("|".join(str(r.get(k, "")) for k in (
                    "date", "amount", "direction", "cp_id", "doc_no", "purpose")
                ).encode()).hexdigest()
                cat, src = classify(r["direction"], r.get("purpose", ""), r.get("knp", ""))
                cur = self.db.execute(
                    "INSERT OR IGNORE INTO transactions (company_id, date, amount, direction, "
                    "counterparty, cp_id, purpose, knp, doc_no, category, category_source, "
                    "fingerprint) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (int(company_id), r["date"], round(r["amount"], 2), r["direction"],
                     r.get("counterparty", "")[:300], r.get("cp_id", ""),
                     r.get("purpose", "")[:1000], r.get("knp", "")[:3],
                     r.get("doc_no", "")[:50], cat, src, fp))
                if cur.rowcount:
                    added += 1
                else:
                    skipped += 1
        return {"added": added, "skipped": skipped}

    def import_file(self, company_id, content_b64: str) -> dict:
        rows = parse_statement(_b64(content_b64), self.company(company_id)["bin"])
        if not rows:
            raise AuditError("В файле не найдено операций")
        res = self.import_rows(company_id, rows)
        res["found"] = len(rows)
        return res

    # ------------------------------------------------------ ЭСФ и лицевой счёт
    def import_esf(self, company_id, content_b64: str) -> dict:
        """Журнал ЭСФ (XML/Excel/CSV). Повторная загрузка обновляет статусы."""
        import kgd
        items, foreign = kgd.parse_esf(_b64(content_b64), self.company(company_id)["bin"])
        return self.import_esf_items(company_id, items, foreign)

    def import_esf_items(self, company_id, items: list[dict], foreign: int = 0) -> dict:
        self.company(company_id)
        if not items:
            raise AuditError("В файле нет ЭСФ этой компании" + (
                f" (пропущено чужих: {foreign} — проверьте БИН компании)" if foreign else ""))
        added = updated = 0
        with self._lock, self.db:
            for i in items:
                key = i["reg_no"] or "|".join(str(i[k]) for k in (
                    "num", "date", "seller_id", "buyer_id", "total"))
                old = self.db.execute("SELECT status FROM invoices WHERE company_id=? AND key=?",
                                      (int(company_id), key)).fetchone()
                self.db.execute(
                    "INSERT INTO invoices (company_id, direction, reg_no, num, date, turnover_date, "
                    "cp_id, counterparty, total, vat, status, kind, key) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT (company_id, key) DO UPDATE "
                    "SET status = excluded.status",
                    (int(company_id), i["direction"], i["reg_no"][:40], i["num"][:40], i["date"],
                     i["turnover_date"] or i["date"], i["cp_id"], i["counterparty"][:300],
                     round(i["total"], 2), round(i["vat"], 2), i["status"], i["kind"], key))
                if not old:
                    added += 1
                elif old[0] != i["status"]:
                    updated += 1
        return {"found": len(items), "added": added, "updated": updated,
                "skipped": len(items) - added - updated, "foreign": foreign}

    def invoices(self, company_id, year=None, limit: int = 5000) -> list[dict]:
        sql, args = "SELECT * FROM invoices WHERE company_id = ?", [int(company_id)]
        if year:
            sql += " AND substr(turnover_date, 1, 4) = ?"
            args.append(str(int(year)))
        return [dict(r) for r in self.db.execute(sql + " ORDER BY date, id LIMIT ?",
                                                 (*args, int(limit)))]

    def import_ledger(self, company_id, content_b64: str) -> dict:
        """Выписка из лицевого счёта КНП (Excel/CSV)."""
        import kgd
        return self.import_ledger_rows(company_id, kgd.parse_ledger(_b64(content_b64)))

    def import_ledger_rows(self, company_id, rows: list[dict]) -> dict:
        self.company(company_id)
        if not rows:
            raise AuditError("В файле не найдено операций лицевого счёта")
        seen: dict[str, int] = defaultdict(int)
        added = 0
        with self._lock, self.db:
            for r in rows:
                base = "|".join(str(r[k]) for k in ("date", "kbk", "kind", "amount", "note"))
                seen[base] += 1  # одинаковые строки в одном файле — разные операции
                fp = hashlib.sha1(f"{base}|{seen[base]}".encode()).hexdigest()
                added += self.db.execute(
                    "INSERT OR IGNORE INTO ledger (company_id, date, kbk, tax_name, kind, amount, "
                    "note, fingerprint) VALUES (?,?,?,?,?,?,?,?)",
                    (int(company_id), r["date"], r["kbk"], r["tax_name"], r["kind"],
                     round(r["amount"], 2), r["note"], fp)).rowcount
        return {"found": len(rows), "added": added, "skipped": len(rows) - added}

    def ledger(self, company_id, year=None) -> list[dict]:
        sql, args = "SELECT * FROM ledger WHERE company_id = ?", [int(company_id)]
        if year:
            sql += " AND substr(date, 1, 4) = ?"
            args.append(str(int(year)))
        return [dict(r) for r in self.db.execute(sql + " ORDER BY date, id", args)]

    def clear_source(self, company_id, source: str) -> None:
        table = {"esf": "invoices", "ledger": "ledger"}.get(source)
        if not table:
            raise AuditError("Неизвестный источник")
        with self._lock, self.db:
            self.db.execute(f"DELETE FROM {table} WHERE company_id = ?", (int(company_id),))

    def sources(self, company_id) -> dict:
        cid = int(company_id)
        one = lambda sql: self.db.execute(sql, (cid,)).fetchone()  # noqa: E731
        return {
            "bank": dict(one("SELECT COUNT(*) AS n, MIN(date) AS first, MAX(date) AS last "
                             "FROM transactions WHERE company_id = ?")),
            "esf": dict(one("SELECT COUNT(*) AS n, MIN(date) AS first, MAX(date) AS last "
                            "FROM invoices WHERE company_id = ?")),
            "ledger": dict(one("SELECT COUNT(*) AS n, MIN(date) AS first, MAX(date) AS last "
                               "FROM ledger WHERE company_id = ?")),
        }

    def transactions(self, company_id, year=None, q: str = "", category: str = "",
                     limit: int = 500) -> list[dict]:
        sql = "SELECT * FROM transactions WHERE company_id = ?"
        args: list = [int(company_id)]
        if year:
            sql += " AND substr(date, 1, 4) = ?"
            args.append(str(int(year)))
        if category:
            sql += " AND category = ?"
            args.append(category)
        if q:
            sql += " AND (counterparty LIKE ? OR purpose LIKE ? OR cp_id LIKE ?)"
            args += [f"%{q}%"] * 3
        sql += " ORDER BY date, id LIMIT ?"
        args.append(int(limit))
        return [dict(r) for r in self.db.execute(sql, args)]

    def set_category(self, tx_id, category: str, source: str = "manual") -> dict:
        if category not in CATEGORIES:
            raise AuditError("Неизвестная категория")
        with self._lock, self.db:
            cur = self.db.execute(
                "UPDATE transactions SET category = ?, category_source = ? WHERE id = ?",
                (category, source, int(tx_id)))
        if not cur.rowcount:
            raise AuditError("Операция не найдена")
        return dict(self.db.execute("SELECT * FROM transactions WHERE id = ?",
                                    (int(tx_id),)).fetchone())

    def clear_transactions(self, company_id) -> None:
        with self._lock, self.db:
            self.db.execute("DELETE FROM transactions WHERE company_id = ?", (int(company_id),))

    def years(self, company_id) -> list[int]:
        return [int(r[0]) for r in self.db.execute(
            "SELECT DISTINCT substr(date, 1, 4) FROM transactions WHERE company_id = ? "
            "ORDER BY 1 DESC", (int(company_id),))]

    # ------------------------------------------------------- декларация, списки
    def declaration(self, company_id, year) -> dict:
        row = self.db.execute("SELECT * FROM declarations WHERE company_id = ? AND year = ?",
                              (int(company_id), int(year))).fetchone()
        return dict(row) if row else {"company_id": int(company_id), "year": int(year),
                                      "declared_income": None, "declared_tax": None,
                                      "paid_tax": None, "due_date": None}

    def save_declaration(self, company_id, year, data: dict) -> dict:
        self.company(company_id)

        def num(k):
            v = data.get(k)
            return None if v in (None, "") else parse_amount(v)

        due = data.get("due_date") or None
        if due:
            due = parse_date(due)
        with self._lock, self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO declarations VALUES (?, ?, ?, ?, ?, ?)",
                (int(company_id), int(year), num("declared_income"), num("declared_tax"),
                 num("paid_tax"), due))
        return self.declaration(company_id, year)

    def watchlist(self, company_id) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT cp_id, note FROM watchlist WHERE company_id = ? ORDER BY cp_id",
            (int(company_id),))]

    def set_watchlist(self, company_id, text: str) -> list[dict]:
        """Список «проблемных» БИН/ИИН (бездействующие, лжепредприятия и т.п.).

        Каждая строка: БИН/ИИН и, через пробел или ';', пометка.
        """
        self.company(company_id)
        items = {}
        for line in (text or "").splitlines():
            m = re.match(r"\s*(\d{12})\s*[;,\t ]?\s*(.*)", line)
            if m:
                items[m.group(1)] = m.group(2).strip()[:200]
        with self._lock, self.db:
            self.db.execute("DELETE FROM watchlist WHERE company_id = ?", (int(company_id),))
            self.db.executemany("INSERT INTO watchlist VALUES (?, ?, ?)",
                                [(int(company_id), k, v) for k, v in items.items()])
        return self.watchlist(company_id)

    # ----------------------------------------------------------- ИИ-отчёты
    def save_ai_report(self, company_id, year, provider: str, text: str) -> dict:
        with self._lock, self.db:
            rid = self.db.execute(
                "INSERT INTO ai_reports (company_id, year, created_at, provider, text) "
                "VALUES (?, ?, ?, ?, ?)",
                (int(company_id), int(year), datetime.now().isoformat(timespec="seconds"),
                 provider, text)).lastrowid
        return dict(self.db.execute("SELECT * FROM ai_reports WHERE id = ?", (rid,)).fetchone())

    def ai_reports(self, company_id) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM ai_reports WHERE company_id = ? ORDER BY id DESC LIMIT 20",
            (int(company_id),))]

    # ------------------------------------------------- портфель (бухгалтер)
    def portfolio(self, year, today: date | None = None) -> dict:
        """Все компании на одном экране: риск, уведомления, долг, чего не хватает."""
        today = today or date.today()
        year = int(year)
        order = {"high": 0, "medium": 1, "low": 2}
        rows = []
        for c in self.list_companies():
            a = self.analyze(c["id"], year, today)
            src = self.sources(c["id"])
            notices = [n for n in a["notices"]["items"] if n["kind"] != "audit"]
            todo = []
            if not a["summary"]["count"]:
                todo.append({"code": "no_bank", "year": year})
            elif year == today.year and src["bank"]["last"] and \
                    (today - date.fromisoformat(src["bank"]["last"])).days > 40:
                todo.append({"code": "stale_bank", "date": src["bank"]["last"]})
            if not src["esf"]["n"]:
                todo.append({"code": "no_esf"})
            if not src["ledger"]["n"]:
                todo.append({"code": "no_ledger"})
            if a["declaration"].get("declared_income") is None:
                todo.append({"code": "no_decl", "year": year})
            rc, tax = a["reconcile"], a["tax"]
            rows.append({
                "id": c["id"], "name": c["name"], "bin": c["bin"],
                "regime": c["regime"], "vat_payer": bool(c["vat_payer"]),
                "risk": a["risk"], "audit_risk": a["notices"]["audit_risk"],
                "findings": len(a["findings"]),
                "findings_high": sum(f["severity"] == "high" for f in a["findings"]),
                "notices": [{"code": n["code"], "title": n["title"],
                             "probability": n["probability"]} for n in notices],
                "debt": rc.get("ledger_debt", 0.0),
                "penalty": tax.get("penalty", 0.0),
                "income": a["summary"]["income"],
                "sources": src, "todo": todo,
            })
        rows.sort(key=lambda r: (order[r["risk"]["level"]], -r["risk"]["score"], r["name"]))
        return {
            "year": year, "companies": rows,
            "totals": {
                "companies": len(rows),
                "high_risk": sum(r["risk"]["level"] == "high" for r in rows),
                "notices": sum(len(r["notices"]) for r in rows),
                "notices_high": sum(n["probability"] == "high" for r in rows for n in r["notices"]),
                "debt": round(sum(r["debt"] for r in rows), 2),
                "need_data": sum(bool(r["todo"]) for r in rows),
            },
        }

    # ---------------------------------------------------------------- анализ
    def analyze(self, company_id, year, today: date | None = None) -> dict:
        comp = self.company(company_id)
        year = int(year)
        law = self.settings()["law"]
        txs = self.transactions(company_id, year, limit=1_000_000)
        watch = {w["cp_id"]: w["note"] for w in self.watchlist(company_id)}
        decl = self.declaration(company_id, year)
        summary = summarize(txs)
        tax = estimate_tax(comp, summary, decl, law, year, today or date.today())
        findings = run_rules(comp, txs, summary, tax, law, watch)
        import kgd
        recon, more = kgd.reconcile(comp, year, txs, self.invoices(company_id, year, 1_000_000),
                                    self.ledger(company_id, year), decl, law, watch,
                                    today or date.today())
        findings = sort_findings(findings + more)
        # Все названия и БИН — чтобы скрыть их перед отправкой в облачный ИИ.
        parties = {(t["cp_id"] or t["counterparty"]): [t["counterparty"], t["cp_id"]]
                   for t in txs if t["cp_id"] or t["counterparty"]}
        for i in self.invoices(company_id, None, 1_000_000):
            parties.setdefault(i["cp_id"] or i["counterparty"], [i["counterparty"], i["cp_id"]])
        result = {
            "company": comp,
            "year": year,
            "law": law,
            "summary": summary,
            "tax": tax,
            "declaration": decl,
            "findings": findings,
            "reconcile": recon,
            "parties": list(parties.values()),
            "risk": risk_level(findings),
        }
        import notices
        result["notices"] = notices.predict(result)
        return result


# ------------------------------------------------------------- агрегаты
def summarize(txs: list[dict]) -> dict:
    by_cat = defaultdict(lambda: {"in": 0.0, "out": 0.0, "count": 0})
    cps: dict[str, dict] = {}
    total_in = total_out = 0.0
    for t in txs:
        c = by_cat[t["category"]]
        c[t["direction"]] += t["amount"]
        c["count"] += 1
        if t["direction"] == "in":
            total_in += t["amount"]
        else:
            total_out += t["amount"]
        key = t["cp_id"] or t["counterparty"].lower() or "—"
        cp = cps.setdefault(key, {"name": t["counterparty"] or "—", "cp_id": t["cp_id"],
                                  "in": 0.0, "out": 0.0, "count": 0})
        cp[t["direction"]] += t["amount"]
        cp["count"] += 1
    income = sum(v["in"] for k, v in by_cat.items() if k == "revenue")
    deductible = sum(v["out"] for k, v in by_cat.items()
                     if k in ("supplier", "salary", "bank_fee"))
    top = sorted(cps.values(), key=lambda c: -(c["in"] + c["out"]))
    return {
        "count": len(txs),
        "total_in": round(total_in, 2),
        "total_out": round(total_out, 2),
        "income": round(income, 2),
        "deductible_out": round(deductible, 2),
        "by_category": {k: {**v, "in": round(v["in"], 2), "out": round(v["out"], 2),
                            "label": CATEGORIES.get(k, k)} for k, v in by_cat.items()},
        "counterparties": [{**c, "in": round(c["in"], 2), "out": round(c["out"], 2)}
                           for c in top[:50]],
        "unclassified": sum(1 for t in txs if t["category_source"] == "default"),
    }


def penalty(amount: float, due: date, today: date, law: dict) -> tuple[float, int]:
    """Пеня по НК РК: недоимка × (множитель × базовая ставка НБРК) / 365 × дни."""
    days = (today - due).days
    if amount <= 0 or days <= 0:
        return 0.0, 0
    rate = law["penalty_multiplier"] * law["nbrk_base_rate"] / 100 / 365
    return round(amount * rate * days, 2), days


def estimate_tax(comp: dict, summary: dict, decl: dict, law: dict, year: int,
                 today: date) -> dict:
    mrp = law["mrp"]
    income = summary["income"]
    out = {
        "regime": comp["regime"],
        "regime_label": REGIMES[comp["regime"]],
        "income": income,
        "vat_threshold": law["vat_threshold_mrp"] * mrp,
        "simplified_limit": law["simplified_limit_mrp"] * mrp,
        "cash_limit": law["cash_limit_mrp"] * mrp,
        "estimated_tax": None,
        "rate": None,
        "note": "",
    }
    if comp["regime"] == "simplified":
        rate = comp["simplified_rate"] if comp["simplified_rate"] is not None \
            else law["simplified_rate"]
        out["rate"] = rate
        out["estimated_tax"] = round(income * rate / 100, 2)
        out["note"] = ("Оценка по поступлениям на счёт, отнесённым к выручке. "
                       "Наличная выручка и взаимозачёты сюда не попадают.")
    elif comp["regime"] == "general":
        if comp["entity_type"] == "too":
            base = max(income - summary["deductible_out"], 0)
            out["rate"] = law["cit_rate"]
            out["estimated_tax"] = round(base * law["cit_rate"] / 100, 2)
            out["note"] = ("Грубая оценка КПН по движению денег (кассовый метод). "
                           "Реальная база — по начислению, с корректировками "
                           "и вычетами по документам.")
        else:
            out["note"] = "Для ИП на ОУР налог по выписке не оценивается."
    else:
        out["note"] = "Для этого режима налог по выписке не оценивается."

    if comp["vat_payer"]:
        out["vat_in_revenue"] = round(income * law["vat_rate"] / (100 + law["vat_rate"]), 2)

    # Сравнение с декларацией
    diff = None
    if decl.get("declared_income") is not None:
        out["income_gap"] = round(income - decl["declared_income"], 2)
    if out["estimated_tax"] is not None and decl.get("declared_tax") is not None:
        diff = round(out["estimated_tax"] - decl["declared_tax"], 2)
        out["tax_gap"] = diff
    unpaid = None
    if decl.get("declared_tax") is not None and decl.get("paid_tax") is not None:
        unpaid = round(decl["declared_tax"] - decl["paid_tax"], 2)
        out["unpaid_declared"] = unpaid
    if decl.get("due_date"):
        due = date.fromisoformat(decl["due_date"])
        base = max(diff or 0, 0) + max(unpaid or 0, 0)
        out["penalty"], out["penalty_days"] = penalty(base, due, today, law)
        out["penalty_base"] = round(base, 2)
        if law["fine_percent"] and diff and diff > 0:
            out["fine"] = round(diff * law["fine_percent"] / 100, 2)
    return out


# --------------------------------------------------------------- правила
SEVERITY_WEIGHT = {"high": 5, "medium": 2, "low": 1}


def _finding(code, severity, title, details, recommendation, amount=0.0, tx_ids=()):
    return {"code": code, "severity": severity, "title": title, "details": details,
            "recommendation": recommendation, "amount": round(amount, 2),
            "tx_ids": list(tx_ids)[:200]}


def fmt_num(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


def fmt_money(x: float) -> str:
    return fmt_num(x) + " ₸"


def run_rules(comp: dict, txs: list[dict], summary: dict, tax: dict, law: dict,
              watch: dict) -> list[dict]:
    f: list[dict] = []
    mrp = law["mrp"]

    # R1. Пороги режима и НДС
    income = summary["income"]
    if comp["regime"] == "simplified" and income > tax["simplified_limit"]:
        f.append(_finding(
            "LIMIT_SIMPLIFIED", "high",
            "Доход превышает предел для упрощённой декларации",
            f"Выручка по выписке {fmt_money(income)} при пределе "
            f"{fmt_money(tax['simplified_limit'])} ({fmt_num(law['simplified_limit_mrp'])} МРП).",
            "Проверьте выручку, подготовьте переход на общеустановленный режим "
            "в срок, установленный НК РК.", income))
    if not comp["vat_payer"] and income > tax["vat_threshold"]:
        f.append(_finding(
            "VAT_THRESHOLD", "high",
            "Оборот выше порога обязательной постановки на учёт по НДС",
            f"Выручка {fmt_money(income)} при пороге {fmt_money(tax['vat_threshold'])} "
            f"({fmt_num(law['vat_threshold_mrp'])} МРП). Компания отмечена как неплательщик НДС.",
            "Проверьте оборот по реализации и сроки подачи уведомления о регистрации "
            "по НДС. Несвоевременная постановка ведёт к доначислению НДС с оборота.",
            income))
    elif not comp["vat_payer"] and income > tax["vat_threshold"] * 0.8:
        f.append(_finding(
            "VAT_NEAR", "medium", "Оборот близок к порогу НДС",
            f"Выручка {fmt_money(income)} — более 80% порога {fmt_money(tax['vat_threshold'])}.",
            "Следите за оборотом помесячно и заранее подготовьтесь к регистрации по НДС."))

    # R2. Расхождение с декларацией
    gap = tax.get("income_gap")
    if gap is not None and gap > max(1, 0.02 * income):
        f.append(_finding(
            "DECL_INCOME_GAP", "high", "Поступлений больше, чем доход в декларации",
            f"По выписке выручка {fmt_money(income)}, в декларации — "
            f"{fmt_money(income - gap)}. Разница {fmt_money(gap)}.",
            "Проверьте классификацию поступлений (займы, возвраты, свои счета). "
            "Если доход занижен — подайте дополнительную декларацию до проверки: "
            "это уменьшает санкции.", gap))
    if tax.get("tax_gap") and tax["tax_gap"] > 0:
        msg = f"Оценка налога выше задекларированного на {fmt_money(tax['tax_gap'])}."
        if tax.get("penalty"):
            msg += f" Пеня на сегодня ≈ {fmt_money(tax['penalty'])} ({tax['penalty_days']} дн.)."
        if tax.get("fine"):
            msg += f" Возможный штраф ≈ {fmt_money(tax['fine'])}."
        f.append(_finding("DECL_TAX_GAP", "high", "Возможное занижение налога", msg,
                          "Пересчитайте налог и при необходимости подайте "
                          "дополнительную декларацию и уплатите недоимку с пеней.",
                          tax["tax_gap"]))
    if tax.get("unpaid_declared") and tax["unpaid_declared"] > 0:
        f.append(_finding("UNPAID", "high", "Задекларированный налог уплачен не полностью",
                          f"Не уплачено {fmt_money(tax['unpaid_declared'])}.",
                          "Погасите недоимку: пеня начисляется за каждый день просрочки.",
                          tax["unpaid_declared"]))

    by_cp: dict[str, list[dict]] = defaultdict(list)
    for t in txs:
        by_cp[t["cp_id"] or t["counterparty"].lower()].append(t)

    # R3. Неверный БИН/ИИН и контрагенты из списка
    bad = [t for t in txs if t["cp_id"] and not check_bin_iin(t["cp_id"])]
    if bad:
        names = sorted({f"{t['counterparty']} ({t['cp_id']})" for t in bad})[:10]
        f.append(_finding("BAD_ID", "medium", "БИН/ИИН контрагента не прошёл проверку",
                          f"{len(bad)} операций: " + "; ".join(names),
                          "Сверьте реквизиты с договором и данными КГД. "
                          "Ошибка в БИН — риск непризнания расходов и зачёта НДС.",
                          sum(t["amount"] for t in bad), (t["id"] for t in bad)))
    hits = [t for t in txs if t["cp_id"] in watch]
    if hits:
        names = sorted({f"{t['counterparty']} ({t['cp_id']}: {watch[t['cp_id']] or 'в списке'})"
                        for t in hits})[:10]
        f.append(_finding(
            "WATCHLIST", "high", "Операции с контрагентами из списка проблемных",
            f"{len(hits)} операций на {fmt_money(sum(t['amount'] for t in hits))}: "
            + "; ".join(names),
            "Соберите доказательства реальности сделок (договоры, акты, ЭСФ, "
            "переписка, доставка). Сделки с лжепредприятиями и бездействующими "
            "налогоплательщиками исключаются из вычетов и зачёта НДС.",
            sum(t["amount"] for t in hits), (t["id"] for t in hits)))

    # R4. Выплаты физлицам за услуги — риск переквалификации в трудовые
    for key, items in by_cp.items():
        pay = [t for t in items if t["direction"] == "out" and t["category"] == "supplier"
               and id_kind(t["cp_id"]) == "iin" and _SERVICES.search(t["purpose"])]
        months = {t["date"][:7] for t in pay}
        if len(months) >= 3:
            total = sum(t["amount"] for t in pay)
            f.append(_finding(
                "GPH_REQUALIFY", "medium",
                f"Регулярные выплаты физлицу за услуги: {items[0]['counterparty'] or key}",
                f"{len(pay)} выплат в {len(months)} месяцах на {fmt_money(total)}.",
                "Если исполнитель работает как сотрудник (график, подчинение, "
                "постоянная функция), договор ГПХ могут переквалифицировать "
                "в трудовой и доначислить ИПН и социальные платежи. "
                "Проверьте договоры и удержание ИПН/взносов.",
                total, (t["id"] for t in pay)))

    # R5. Наличные
    cash = [t for t in txs if t["category"] == "cash" and t["direction"] == "out"]
    total_cash = sum(t["amount"] for t in cash)
    if total_cash and (total_cash > 0.1 * max(summary["total_out"], 1)
                       or total_cash > law["cash_limit_mrp"] * mrp):
        f.append(_finding(
            "CASH", "medium", "Значительное снятие наличных",
            f"Снято {fmt_money(total_cash)} ({len(cash)} операций) — "
            f"{total_cash / max(summary['total_out'], 1):.0%} всех списаний.",
            f"Подтвердите расход авансовыми отчётами и первичкой. Расходы по сделке "
            f"свыше {fmt_money(law['cash_limit_mrp'] * mrp)} ({fmt_num(law['cash_limit_mrp'])} МРП), "
            "оплаченные наличными, не относятся на вычеты. Неподтверждённые суммы "
            "могут счесть доходом работника.",
            total_cash, (t["id"] for t in cash)))

    # R6. Дробление платежей
    limit = law["cash_limit_mrp"] * mrp
    split_ids, split_sum, split_names = [], 0.0, set()
    for key, items in by_cp.items():
        outs = sorted((t for t in items if t["direction"] == "out"), key=lambda t: t["date"])
        i = 0
        while i < len(outs):
            j = i
            group = [outs[i]]
            while (j + 1 < len(outs) and
                   (date.fromisoformat(outs[j + 1]["date"]) -
                    date.fromisoformat(outs[i]["date"])).days <= 3):
                j += 1
                group.append(outs[j])
            total = sum(t["amount"] for t in group)
            if (len(group) >= 3 and all(t["amount"] < limit for t in group)
                    and total >= limit):
                split_ids += [t["id"] for t in group]
                split_sum += total
                split_names.add(group[0]["counterparty"] or key)
            i = j + 1
    if split_ids:
        f.append(_finding(
            "SPLIT", "medium", "Похоже на дробление платежей",
            f"Серии из 3+ платежей одному получателю за 3 дня, каждый ниже "
            f"{fmt_money(limit)}, в сумме выше: {', '.join(sorted(split_names)[:8])}.",
            "Проверьте, нет ли одной сделки, разбитой на части. Дробление "
            "привлекает внимание банков (финмониторинг) и КГД.",
            split_sum, split_ids))

    # R7. Концентрация на одном поставщике
    out_total = summary["total_out"]
    for key, items in by_cp.items():
        amt = sum(t["amount"] for t in items if t["direction"] == "out"
                  and t["category"] == "supplier")
        if out_total and amt > 0.3 * out_total and amt > 1000 * mrp:
            f.append(_finding(
                "CONCENTRATION", "low",
                f"Крупная доля расходов на одного поставщика: {items[0]['counterparty'] or key}",
                f"{fmt_money(amt)} — {amt / out_total:.0%} всех списаний.",
                "Убедитесь, что по поставщику есть полный пакет: договор, ЭСФ, "
                "акты/накладные, подтверждение доставки. Крупные поставщики "
                "проверяются в первую очередь.", amt,
                (t["id"] for t in items if t["direction"] == "out")))

    # R8. Встречные потоки
    for key, items in by_cp.items():
        i_ = sum(t["amount"] for t in items if t["direction"] == "in" and t["category"] == "revenue")
        o_ = sum(t["amount"] for t in items if t["direction"] == "out" and t["category"] == "supplier")
        if i_ > 100 * mrp and o_ > 100 * mrp and min(i_, o_) / max(i_, o_) > 0.5:
            f.append(_finding(
                "CIRCULAR", "medium",
                f"Встречные потоки с контрагентом: {items[0]['counterparty'] or key}",
                f"Получено {fmt_money(i_)}, перечислено {fmt_money(o_)}.",
                "Взаимные платежи сопоставимого объёма похожи на транзит или "
                "фиктивный оборот. Подготовьте объяснение экономического смысла.",
                i_ + o_, (t["id"] for t in items)))

    # R9. Размытые назначения платежей
    vague = [t for t in txs if t["direction"] == "out" and t["category"] == "supplier"
             and t["amount"] >= 100 * mrp and not _DOC_REF.search(t["purpose"])]
    if vague:
        f.append(_finding(
            "VAGUE_PURPOSE", "low", "Крупные платежи без ссылки на документ",
            f"{len(vague)} платежей на {fmt_money(sum(t['amount'] for t in vague))} — "
            "в назначении нет номера договора, счёта или даты.",
            "Сопоставьте каждый платёж с договором, ЭСФ и актом. Расход без "
            "первичных документов не принимается к вычету.",
            sum(t["amount"] for t in vague), (t["id"] for t in vague)))

    # R10. НДС в назначении у неплательщика / «без НДС» у плательщика
    if not comp["vat_payer"]:
        vat_in = [t for t in txs if t["direction"] == "in" and _VAT_IN_PURPOSE.search(t["purpose"])]
        if vat_in:
            f.append(_finding(
                "VAT_IN_PURPOSE", "medium", "Покупатели платят «в т.ч. НДС», а компания не плательщик НДС",
                f"{len(vat_in)} поступлений на {fmt_money(sum(t['amount'] for t in vat_in))}.",
                "Проверьте, не выписывались ли счета или ЭСФ с НДС. Выделенный "
                "НДС может потребоваться уплатить в бюджет.",
                sum(t["amount"] for t in vat_in), (t["id"] for t in vat_in)))
    else:
        no_vat = [t for t in txs if t["direction"] == "out" and t["category"] == "supplier"
                  and _NO_VAT.search(t["purpose"]) and t["amount"] >= 100 * mrp]
        if no_vat:
            f.append(_finding(
                "NO_VAT_SUPPLIER", "low", "Крупные закупки «без НДС»",
                f"{len(no_vat)} платежей на {fmt_money(sum(t['amount'] for t in no_vat))}.",
                "Нет НДС к зачёту. Если поставщик должен быть плательщиком НДС "
                "по обороту — проверьте его статус.",
                sum(t["amount"] for t in no_vat), (t["id"] for t in no_vat)))

    # R11. Займы физлицам / от физлиц
    loans = [t for t in txs if t["category"] == "loan" and id_kind(t["cp_id"]) == "iin"]
    if loans:
        f.append(_finding(
            "LOANS_INDIVIDUALS", "low", "Займы с физическими лицами",
            f"{len(loans)} операций на {fmt_money(sum(t['amount'] for t in loans))}.",
            "Займы учредителю/работнику без возврата могут быть признаны его "
            "доходом (ИПН). Полученные займы должны быть оформлены договором, "
            "иначе их сочтут выручкой.",
            sum(t["amount"] for t in loans), (t["id"] for t in loans)))

    # R12. Крупные поступления от физлиц без понятного основания
    from_people = [t for t in txs if t["direction"] == "in" and t["category"] == "revenue"
                   and id_kind(t["cp_id"]) == "iin" and t["amount"] >= 300 * mrp
                   and not _DOC_REF.search(t["purpose"])]
    if from_people:
        f.append(_finding(
            "INFLOW_INDIVIDUALS", "medium", "Крупные поступления от физлиц без основания",
            f"{len(from_people)} поступлений на "
            f"{fmt_money(sum(t['amount'] for t in from_people))} без ссылки на договор.",
            "Определите, что это: выручка, заём учредителя или взнос в капитал. "
            "Без договора займа поступление считается доходом; если это выручка — "
            "она должна быть в декларации.",
            sum(t["amount"] for t in from_people), (t["id"] for t in from_people)))

    # R13. Неразобранные операции
    if summary["unclassified"] and summary["unclassified"] > 0.3 * max(summary["count"], 1):
        f.append(_finding(
            "UNCLASSIFIED", "low", "Много операций без явной категории",
            f"{summary['unclassified']} из {summary['count']} операций отнесены к "
            "выручке/поставщикам по умолчанию.",
            "Проверьте категории вручную или нажмите «Разобрать с ИИ»: займы и "
            "возвраты, ошибочно отнесённые к выручке, завышают налог."))

    return sort_findings(f)


def sort_findings(f: list[dict]) -> list[dict]:
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(f, key=lambda x: (order[x["severity"]], -x["amount"]))


def risk_level(findings: list[dict]) -> dict:
    score = sum(SEVERITY_WEIGHT[f["severity"]] for f in findings)
    if any(f["severity"] == "high" for f in findings) or score >= 8:
        level, label = "high", "Высокий"
    elif score >= 3:
        level, label = "medium", "Средний"
    else:
        level, label = "low", "Низкий"
    return {"score": score, "level": level, "label": label}


def findings_csv(analysis: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Код", "Уровень", "Риск", "Подробности", "Сумма, ₸", "Рекомендация"])
    sev = {"high": "высокий", "medium": "средний", "low": "низкий"}
    for f in analysis["findings"]:
        w.writerow([f["code"], sev[f["severity"]], f["title"], f["details"],
                    f"{f['amount']:.2f}".replace(".", ","), f["recommendation"]])
    return "﻿" + buf.getvalue()


# ------------------------------------------------------------ демо-данные
def demo_rows(year: int) -> list[dict]:
    """Выписка вымышленной компании с типичными рисками — чтобы попробовать."""
    import random
    rnd = random.Random(year)
    customers = [("ТОО «Альфа Трейд»", make_id("19044001234")), ("ТОО «Степь Логистик»", make_id("08054000321")),
                 ("ИП Касымов", make_id("85031230012"))]
    rows = []

    def add(d, amt, direction, cp, cp_id, purpose, knp=""):
        rows.append({"date": d, "amount": float(amt), "direction": direction,
                     "counterparty": cp, "cp_id": cp_id, "purpose": purpose, "knp": knp,
                     "doc_no": str(len(rows) + 1)})

    for m in range(1, 13):
        for c, cid in customers:
            add(f"{year}-{m:02d}-{rnd.randint(1, 27):02d}", rnd.randint(900, 1600) * 1000,
                "in", c, cid, f"Оплата по счёту № {m}{rnd.randint(10, 99)} за товар, в т.ч. НДС")
        add(f"{year}-{m:02d}-05", 2_400_000, "out", "ТОО «Сырьё Снаб»", make_id("10014001122"),
            f"Оплата по договору № 15/{year} за материалы")
        add(f"{year}-{m:02d}-10", 350_000, "out", "Ахметов Ержан", make_id("90010130012"),
            "Оплата услуг по договору возмездного оказания услуг")
        add(f"{year}-{m:02d}-25", 1_800_000, "out", "АО «Банк»", "", "Заработная плата за месяц")
        add(f"{year}-{m:02d}-25", 210_000, "out", "НАО ГК для граждан", "", "Пенсионные взносы",
            "010")
        add(f"{year}-{m:02d}-28", 3_500, "out", "АО «Банк»", "", "Комиссия за обслуживание счёта")
    add(f"{year}-03-14", 5_000_000, "in", "Сапаров Нурлан", make_id("82071530045"),
        "Перечисление денег")
    add(f"{year}-04-02", 6_000_000, "out", "Наличные", "", "Снятие наличных на хоз. нужды")
    for day in (17, 18, 19):
        add(f"{year}-06-{day}", 1_900_000, "out", "ТОО «Быстрый Сервис»", "123456789012",
            "Оплата за услуги")
    add(f"{year}-09-09", 8_000_000, "out", "ТОО «Альфа Трейд»", make_id("19044001234"),
        "Оплата за товар")
    return rows


def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1)
