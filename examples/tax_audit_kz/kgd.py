"""Данные из ИС ЭСФ и кабинета налогоплательщика (КНП) и сверка с банком.

Программа не входит в кабинеты сама: пользователь выгружает файлы
(журнал ЭСФ в XML/Excel, выписку из лицевого счёта в Excel/CSV) и
загружает их сюда. Ключ ЭЦП программе не нужен.

Разбор терпим к разным вариантам выгрузок: колонки ищутся по словам в
заголовке, теги XML — по локальному имени без учёта пространств имён.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from xml.etree import ElementTree as ET

from taxaudit import (AuditError, _finding, _norm_id, check_bin_iin, decode_bytes,
                      demo_rows, fmt_money, id_kind, make_id, parse_amount, parse_date)

ESF_STATUSES = {
    "active": "Действующий",
    "revoked": "Отозван",
    "cancelled": "Аннулирован",
    "declined": "Отклонён",
}
LEDGER_KINDS = {
    "accrued": "Начислено",
    "paid": "Уплачено",
    "penalty": "Пеня",
    "fine": "Штраф",
    "other": "Прочее (зачёт, возврат)",
}
# ЭСФ выписывается не позднее 15 календарных дней после даты оборота (НК РК).
ESF_DEADLINE_DAYS = 15


# ------------------------------------------------------------------ таблицы
def _col_index(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def read_xlsx(raw: bytes) -> list[list[str]]:
    """Первый лист .xlsx как список строк (без сторонних библиотек)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        names = set(z.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")):
                shared.append("".join(t.text or "" for t in si.iter() if _local(t.tag) == "t"))
        sheet = "xl/worksheets/sheet1.xml"
        if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
            wb = ET.fromstring(z.read("xl/workbook.xml"))
            first = next((e for e in wb.iter() if _local(e.tag) == "sheet"), None)
            rid = next((v for k, v in (first.attrib.items() if first is not None else [])
                        if _local(k) == "id"), None)
            for rel in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")):
                if rel.get("Id") == rid:
                    target = rel.get("Target", "").lstrip("/")
                    sheet = target if target.startswith("xl/") else "xl/" + target
        root = ET.fromstring(z.read(sheet))
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise AuditError("Не удалось прочитать Excel-файл. Сохраните его как .xlsx или CSV") \
            from None
    rows = []
    for row in root.iter():
        if _local(row.tag) != "row":
            continue
        cells: dict[int, str] = {}
        for i, c in enumerate(e for e in row if _local(e.tag) == "c"):
            col = _col_index(c.get("r")) if c.get("r") else i
            kind = c.get("t", "")
            if kind == "inlineStr":
                val = "".join(t.text or "" for t in c.iter() if _local(t.tag) == "t")
            else:
                v = next((e.text for e in c if _local(e.tag) == "v"), None) or ""
                val = shared[int(v)] if kind == "s" and v.isdigit() and int(v) < len(shared) else v
            cells[col] = val.strip()
        if cells:
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return rows


def read_table(raw: bytes) -> list[list[str]]:
    """Таблица из .xlsx или CSV/TSV (UTF-8 или Windows-1251)."""
    if raw[:2] == b"PK":
        return read_xlsx(raw)
    if raw[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise AuditError("Старый формат .xls не поддерживается: сохраните файл как .xlsx или CSV")
    text = decode_bytes(raw)
    sample = text[:4096]
    delim = max((";", ",", "\t"), key=sample.count)
    return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), delimiter=delim)]


def _cell_date(v: str) -> str:
    """Дата из ячейки: текст, «дата время» или число дней Excel."""
    v = (v or "").strip()
    return parse_date(v.split(" ")[0].split("T")[0]) if v else ""


def _h(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower().replace("ё", "е")).strip()


def _find_header(rows: list[list[str]], field_of, required) -> tuple[int, dict[str, int]]:
    for n, row in enumerate(rows[:40]):
        idx: dict[str, int] = {}
        for i, cell in enumerate(row):
            f = field_of(_h(cell)) if cell else None
            if f and f not in idx:
                idx[f] = i
        if required(idx):
            return n, idx
    return -1, {}


# --------------------------------------------------------------------- ЭСФ
def _esf_field(h: str) -> str | None:
    seller = "поставщ" in h or "продав" in h or "seller" in h
    buyer = "получат" in h or "покупат" in h or "customer" in h or "buyer" in h
    ident = "бин" in h or "иин" in h or "tin" in h
    if "регистрац" in h or h.startswith("рег.") or "registration" in h:
        return "reg_no"
    if "дата" in h and "оборот" in h:
        return "turnover_date"
    if ident and seller:
        return "seller_id"
    if ident and buyer:
        return "buyer_id"
    if seller:
        return "seller_name"
    if buyer:
        return "buyer_name"
    if "статус" in h or "status" in h:
        return "status"
    if "без ндс" in h or "без косвен" in h or "без учета ндс" in h:
        return "net"
    if "ндс" in h and "с ндс" not in h and "с учетом" not in h:
        return "vat"
    if ("с ндс" in h or "с учетом" in h or "всего" in h or "итого" in h
            or "стоимость" in h or h in ("сумма", "сумма эсф")):
        return "total"
    if "дата" in h:
        return "date"
    if "номер" in h or h in ("№", "n"):
        return "num"
    if h.startswith("вид") or h.startswith("тип"):
        return "kind"
    return None


def _status(text: str) -> str:
    s = _h(text)
    if "отозв" in s or "revok" in s:
        return "revoked"
    if "аннулир" in s or "cancel" in s:
        return "cancelled"
    if "отклон" in s or "declin" in s:
        return "declined"
    if "черновик" in s or "draft" in s:
        return "draft"
    return "active"


def _kind(text: str) -> str:
    s = _h(text)
    if "исправ" in s or "fixed" in s:
        return "fixed"
    if "дополн" in s or "additional" in s:
        return "additional"
    return "ordinary"


def _esf_from_table(rows: list[list[str]]) -> list[dict]:
    n, idx = _find_header(rows, _esf_field, lambda i: "date" in i and "total" in i
                          and ("seller_id" in i or "buyer_id" in i))
    if n < 0:
        raise AuditError("Не найдена строка заголовка журнала ЭСФ: нужны колонки с датой, "
                         "БИН/ИИН поставщика или получателя и стоимостью с НДС")
    out = []
    for row in rows[n + 1:]:
        def get(f):
            i = idx.get(f)
            return row[i] if i is not None and i < len(row) else ""
        if not any(row) or not get("total"):
            continue
        try:
            d = _cell_date(get("date"))
        except AuditError:
            continue  # строки итогов и пояснений
        total = parse_amount(get("total"))
        vat = parse_amount(get("vat")) if get("vat") else 0.0
        if not get("vat") and get("net"):
            vat = round(total - parse_amount(get("net")), 2)
        out.append({
            "reg_no": get("reg_no"), "num": get("num"), "date": d,
            "turnover_date": _cell_date(get("turnover_date")) if get("turnover_date") else d,
            "seller_id": _norm_id(get("seller_id")), "seller_name": get("seller_name"),
            "buyer_id": _norm_id(get("buyer_id")), "buyer_name": get("buyer_name"),
            "total": total, "vat": vat, "status": _status(get("status")),
            "kind": _kind(get("kind")),
        })
    return out


def _child(el, *names):
    for e in el:
        if _local(e.tag) in names:
            return e
    return None


def _text(el, *path) -> str:
    for name in path:
        if el is None:
            return ""
        el = _child(el, name)
    return (el.text or "").strip() if el is not None else ""


def _party(inv, group: str, one: str) -> tuple[str, str]:
    g = _child(inv, group)
    p = _child(g, one) if g is not None else _child(inv, one)
    if p is None:
        return "", ""
    return _norm_id(_text(p, "tin")), _text(p, "name")


def _esf_from_xml(text: str) -> list[dict]:
    if "<!DOCTYPE" in text[:2000].upper():
        raise AuditError("XML с DOCTYPE не принимается")
    try:
        root = ET.fromstring(text.encode("utf-8"))
    except ET.ParseError as e:
        raise AuditError(f"Файл XML повреждён: {e}") from None
    out: list[dict] = []

    def walk(el, info: dict):
        name = _local(el.tag)
        meta = dict(info)
        # Обёртки выгрузок: регистрационный номер и статус лежат рядом с ЭСФ.
        for k, tags in (("reg_no", ("registrationNumber", "regNumber")),
                        ("status", ("invoiceStatus", "status")),
                        ("id", ("invoiceId",))):
            v = next((_text(el, t) for t in tags if _child(el, t) is not None), "")
            if v:
                meta[k] = v
        body = (el.text or "").strip()
        if name in ("invoiceBody", "invoice", "body") and body.startswith("<"):
            # В ответах SOAP сам ЭСФ лежит строкой внутри тега.
            try:
                walk(ET.fromstring(body.encode("utf-8")), meta)
            except ET.ParseError:
                pass
            return
        if name == "invoice" and (_child(el, "sellers") is not None
                                   or _child(el, "seller") is not None):
            out.append(_esf_from_element(el, meta))
            return
        for ch in el:
            walk(ch, meta)

    walk(root, {})
    return out


def _esf_from_element(inv, meta: dict) -> dict:
    seller_id, seller_name = _party(inv, "sellers", "seller")
    buyer_id, buyer_name = _party(inv, "customers", "customer")
    ps = _child(inv, "productSet")
    total = parse_amount(_text(ps, "totalPriceWithTax")) if ps is not None else 0.0
    vat = parse_amount(_text(ps, "totalNdsAmount")) if ps is not None else 0.0
    if not total and ps is not None:
        total = parse_amount(_text(ps, "totalPriceWithoutTax")) + vat
    d = parse_date(_text(inv, "date")) if _text(inv, "date") else ""
    td = _text(inv, "turnoverDate")
    return {
        "reg_no": meta.get("reg_no", "") or _text(inv, "registrationNumber"),
        "num": _text(inv, "num"), "date": d,
        "turnover_date": parse_date(td) if td else d,
        "seller_id": seller_id, "seller_name": seller_name,
        "buyer_id": buyer_id, "buyer_name": buyer_name,
        "total": total, "vat": vat,
        "status": _status(meta.get("status", "")),
        "kind": _kind(_text(inv, "invoiceType")),
    }


def parse_esf(raw: bytes, own_id: str) -> tuple[list[dict], int]:
    """ЭСФ из XML (ИС ЭСФ, ответы API) или журнала Excel/CSV.

    Возвращает (ЭСФ компании, сколько строк пропущено как чужие).
    direction: in — получен компанией (покупка), out — выписан ею (продажа).
    """
    if not own_id:
        raise AuditError("Укажите БИН/ИИН компании на вкладке «Компания»: "
                         "по нему ЭСФ делятся на полученные и выписанные")
    head = raw[:200].lstrip(b"\xef\xbb\xbf \r\n\t")
    if head.startswith(b"<"):
        items = _esf_from_xml(decode_bytes(raw))
    else:
        items = _esf_from_table(read_table(raw))
    out, foreign = [], 0
    for it in items:
        if it["status"] == "draft" or not it["date"]:
            continue
        if it["seller_id"] == own_id:
            it["direction"], it["cp_id"], it["counterparty"] = "out", it["buyer_id"], it["buyer_name"]
        elif it["buyer_id"] == own_id:
            it["direction"], it["cp_id"], it["counterparty"] = "in", it["seller_id"], it["seller_name"]
        else:
            foreign += 1
            continue
        out.append(it)
    return out, foreign


# ---------------------------------------------------- лицевой счёт (КНП)
def _ledger_field(h: str) -> str | None:
    if "кбк" in h or "бюджетн" in h and "классиф" in h:
        return "kbk"
    if "дата" in h:
        return "date"
    if "пен" in h and ("начисл" in h or h.startswith("пен")):
        return "penalty"
    if "штраф" in h:
        return "fine"
    if "начисл" in h:
        return "accrued"
    if "уплач" in h or "поступ" in h or "оплач" in h or h == "уплата":
        return "paid"
    if "вид" in h or "операц" in h or "тип" in h:
        return "op"
    if "наимен" in h or "налог" in h or "платеж" in h:
        return "tax_name"
    if h.startswith("сумма"):
        return "amount"
    return None


def _op_kind(text: str) -> str:
    s = _h(text)
    if "пен" in s:
        return "penalty"
    if "штраф" in s:
        return "fine"
    if "начисл" in s or "по форме" in s or "деклар" in s or "уведомл" in s:
        return "accrued"
    if "уплат" in s or "оплат" in s or "поступ" in s or "платеж" in s:
        return "paid"
    return "other"


def parse_ledger(raw: bytes) -> list[dict]:
    """Выписка из лицевого счёта КНП: по операциям или со столбцами сумм."""
    rows = read_table(raw)
    n, idx = _find_header(rows, _ledger_field, lambda i: "date" in i and (
        "amount" in i or "accrued" in i or "paid" in i))
    if n < 0:
        raise AuditError("Не найдена строка заголовка лицевого счёта: нужны колонки «Дата» и "
                         "«Сумма» (или «Начислено»/«Уплачено»), желательно «КБК»")
    out = []
    kbk, tax_name = "", ""
    for row in rows[n + 1:]:
        def get(f):
            i = idx.get(f)
            return row[i] if i is not None and i < len(row) else ""
        if not any(row):
            continue
        # КБК бывает только в строке-заголовке группы
        if get("kbk"):
            m = re.search(r"\d{6}", get("kbk"))
            kbk = m.group(0) if m else kbk
        if get("tax_name"):
            tax_name = get("tax_name")
        try:
            d = _cell_date(get("date"))
        except AuditError:
            continue
        if not d:
            continue
        base = {"date": d, "kbk": kbk, "tax_name": tax_name[:200]}
        if "amount" in idx:
            amt = parse_amount(get("amount"))
            if amt:
                kind = _op_kind(get("op")) if get("op") else ("paid" if amt < 0 else "accrued")
                out.append({**base, "kind": kind, "amount": abs(amt), "note": get("op")[:200]})
        for kind in ("accrued", "paid", "penalty", "fine"):
            if kind in idx:
                amt = parse_amount(get(kind))
                if amt:
                    out.append({**base, "kind": kind, "amount": abs(amt), "note": ""})
    return out


# -------------------------------------------------------------- сверка
def _cp_sums(txs, direction: str, cats: tuple[str, ...]) -> dict[str, float]:
    s: dict[str, float] = defaultdict(float)
    for t in txs:
        if t["direction"] == direction and t["category"] in cats and t["cp_id"]:
            s[t["cp_id"]] += t["amount"]
    return s


def reconcile(comp: dict, year: int, txs: list[dict], invoices: list[dict],
              ledger: list[dict], decl: dict, law: dict, watch: dict,
              today: date) -> tuple[dict, list[dict]]:
    """Сверка банка, ЭСФ, лицевого счёта и декларации.

    Возвращает (сводка для экрана, список рисков).
    """
    mrp = law["mrp"]
    f: list[dict] = []
    active = [i for i in invoices if i["status"] == "active"]
    got = [i for i in active if i["direction"] == "in"]
    issued = [i for i in active if i["direction"] == "out"]
    stats: dict = {"has_esf": bool(invoices), "has_ledger": bool(ledger)}

    def tot(items, k="total"):
        return round(sum(i[k] for i in items), 2)

    if invoices:
        stats.update({
            "esf_in_count": len(got), "esf_in_total": tot(got), "esf_in_vat": tot(got, "vat"),
            "esf_out_count": len(issued), "esf_out_total": tot(issued),
            "esf_out_vat": tot(issued, "vat"),
            "esf_inactive": sum(1 for i in invoices if i["status"] != "active"),
        })
        if comp["vat_payer"]:
            stats["vat_payable"] = round(stats["esf_out_vat"] - stats["esf_in_vat"], 2)

        paid_to = _cp_sums(txs, "out", ("supplier", "cash", "other"))
        got_from = _cp_sums(txs, "in", ("revenue",))
        esf_in_by = defaultdict(list)
        for i in got:
            esf_in_by[i["cp_id"]].append(i)
        esf_out_by = defaultdict(list)
        for i in issued:
            esf_out_by[i["cp_id"]].append(i)
        names = {i["cp_id"]: i["counterparty"] for i in invoices}
        for t in txs:
            names.setdefault(t["cp_id"], t["counterparty"])
        tol = lambda base: max(100 * mrp, 0.1 * base)  # noqa: E731

        # Отозванные/аннулированные ЭСФ, по которым были оплаты
        dead = [i for i in invoices if i["direction"] == "in" and i["status"] != "active"
                and paid_to.get(i["cp_id"])]
        if dead:
            vat = sum(i["vat"] for i in dead)
            f.append(_finding(
                "ESF_REVOKED", "high" if comp["vat_payer"] and vat else "medium",
                "Оплачены поставщики, чьи ЭСФ отозваны или аннулированы",
                f"{len(dead)} ЭСФ на {fmt_money(sum(i['total'] for i in dead))} "
                f"(НДС {fmt_money(vat)}) не действуют, а платежи этим поставщикам есть: "
                + ", ".join(sorted({names.get(i['cp_id']) or i['cp_id'] for i in dead})[:5]) + ".",
                "Запросите у поставщиков исправленные ЭСФ. По недействующему ЭСФ НДС "
                "в зачёт не берётся, а расход может быть не принят на вычет.",
                sum(i["total"] for i in dead)))

        # Оплаты поставщикам без ЭСФ
        # Физлица ЭСФ не выписывают и не получают: берём организации и ИП.
        def business(cp):
            return check_bin_iin(cp) and (id_kind(cp) == "bin"
                                          or _h(names.get(cp, "")).startswith("ип "))

        no_esf = [(cp, s) for cp, s in paid_to.items()
                  if business(cp) and s - sum(i["total"] for i in esf_in_by.get(cp, [])) > tol(s)
                  and cp not in watch]
        if no_esf:
            gap = sum(s - sum(i["total"] for i in esf_in_by.get(cp, [])) for cp, s in no_esf)
            ids = [t["id"] for t in txs if t["direction"] == "out" and t["cp_id"] in dict(no_esf)]
            f.append(_finding(
                "PAID_NO_ESF", "high" if comp["vat_payer"] else "medium",
                "Платежи поставщикам без ЭСФ",
                f"{len(no_esf)} поставщикам перечислено больше, чем получено ЭСФ, на "
                f"{fmt_money(gap)}: " + ", ".join(
                    (names.get(cp) or cp) for cp, _ in sorted(no_esf, key=lambda x: -x[1])[:5])
                + ".",
                "Проверьте, выписаны ли ЭСФ (поставщик мог ошибиться в БИН) или это авансы. "
                "Без ЭСФ НДС не берётся в зачёт; расходы без первичных документов "
                "не относятся на вычеты.", gap, ids))

        # ЭСФ получены, оплаты нет
        cutoff = (today - timedelta(days=90)).isoformat()
        unpaid = [(cp, items) for cp, items in esf_in_by.items()
                  if sum(i["total"] for i in items) - paid_to.get(cp, 0) >
                  tol(sum(i["total"] for i in items))
                  and min(i["date"] for i in items) < cutoff]
        if unpaid:
            gap = sum(sum(i["total"] for i in it) - paid_to.get(cp, 0) for cp, it in unpaid)
            f.append(_finding(
                "ESF_NOT_PAID", "low", "Полученные ЭСФ не оплачены через банк",
                f"По {len(unpaid)} поставщикам ЭСФ больше, чем оплат, на {fmt_money(gap)}.",
                "Если долг реален — он должен быть в акте сверки. Кредиторская задолженность "
                "с истёкшим сроком исковой давности включается в доход; оплата наличными "
                "свыше лимита не даёт вычета.", gap))

        # Выручка без выписанных ЭСФ
        sales_gap = [(cp, s) for cp, s in got_from.items()
                     if business(cp) and s - sum(i["total"] for i in esf_out_by.get(cp, []))
                     > tol(s)]
        if sales_gap:
            gap = sum(s - sum(i["total"] for i in esf_out_by.get(cp, [])) for cp, s in sales_gap)
            ids = [t["id"] for t in txs if t["direction"] == "in"
                   and t["category"] == "revenue" and t["cp_id"] in dict(sales_gap)]
            f.append(_finding(
                "SALES_NO_ESF", "high" if comp["vat_payer"] else "medium",
                "Поступления от покупателей без выписанных ЭСФ",
                f"От {len(sales_gap)} покупателей получено больше, чем выписано ЭСФ, на "
                f"{fmt_money(gap)}.",
                "Плательщик НДС обязан выписать ЭСФ на каждую реализацию; ЭСФ также "
                "обязателен в ряде других случаев. Если это авансы — выпишите ЭСФ после "
                "отгрузки; если это не выручка — смените категорию операции.", gap, ids))

        # Выписанные ЭСФ больше дохода в декларации
        if decl.get("declared_income") is not None and stats["esf_out_total"]:
            base = stats["esf_out_total"] - (stats["esf_out_vat"] if comp["vat_payer"] else 0)
            diff = base - decl["declared_income"]
            if diff > max(100 * mrp, 0.02 * base):
                f.append(_finding(
                    "ESF_OVER_DECL", "high", "Выписанные ЭСФ больше дохода в декларации",
                    f"Оборот по выписанным ЭСФ {fmt_money(base)}"
                    + (" без НДС" if comp["vat_payer"] else "")
                    + f", в декларации {fmt_money(decl['declared_income'])}, разница "
                    f"{fmt_money(diff)}. КГД сверяет эти данные автоматически.",
                    "Проверьте, не пропущен ли доход в декларации. Если ЭСФ ошибочный — "
                    "выпишите исправленный или отзовите его.", diff))

        # Проблемные поставщики в ЭСФ
        bad = [i for i in got if i["cp_id"] in watch or (i["cp_id"] and not check_bin_iin(i["cp_id"]))]
        if bad:
            f.append(_finding(
                "ESF_WATCHLIST", "high", "ЭСФ от проблемных или неверных БИН",
                f"{len(bad)} ЭСФ на {fmt_money(sum(i['total'] for i in bad))}: "
                + ", ".join(sorted({names.get(i['cp_id']) or i['cp_id'] for i in bad})[:5]) + ".",
                "НДС по ЭСФ от бездействующих и лжепредприятий исключается из зачёта, "
                "расходы снимаются с вычетов. Подготовьте доказательства реальности сделки.",
                sum(i["total"] for i in bad)))

        # Поздно выписанные ЭСФ
        late = [i for i in issued if i["turnover_date"] and i["date"] and
                (date.fromisoformat(i["date"]) - date.fromisoformat(i["turnover_date"])).days
                > ESF_DEADLINE_DAYS]
        if late:
            f.append(_finding(
                "ESF_LATE", "medium", "ЭСФ выписаны позже срока",
                f"{len(late)} ЭСФ выписаны позже {ESF_DEADLINE_DAYS} календарных дней после "
                "даты оборота.",
                "Выписывайте ЭСФ в срок: за нарушение предусмотрена ответственность, "
                "а у покупателя могут быть вопросы к зачёту НДС.",
                sum(i["total"] for i in late)))

    if ledger:
        by_kbk: dict[str, dict] = {}
        for r in ledger:
            k = by_kbk.setdefault(r["kbk"] or "—", {"kbk": r["kbk"] or "—",
                                                    "tax_name": r["tax_name"],
                                                    **{x: 0.0 for x in LEDGER_KINDS}})
            k[r["kind"]] += r["amount"]
            k["tax_name"] = k["tax_name"] or r["tax_name"]
        rows = []
        for k in by_kbk.values():
            k = {x: (round(v, 2) if isinstance(v, float) else v) for x, v in k.items()}
            k["debt"] = round(k["accrued"] + k["penalty"] + k["fine"] - k["paid"], 2)
            rows.append(k)
        rows.sort(key=lambda r: r["kbk"])
        stats["ledger"] = rows
        for x in ("accrued", "paid", "penalty", "fine"):
            stats["ledger_" + x] = round(sum(r[x] for r in rows), 2)
        debt_rows = [r for r in rows if r["debt"] > 1]
        stats["ledger_debt"] = round(sum(r["debt"] for r in debt_rows), 2)

        if debt_rows:
            f.append(_finding(
                "LEDGER_DEBT", "high", "Задолженность по лицевому счёту",
                "Начислено больше, чем уплачено: " + "; ".join(
                    f"КБК {r['kbk']} — {fmt_money(r['debt'])}" for r in debt_rows[:6]) + ".",
                "Погасите недоимку: пеня начисляется за каждый день просрочки, "
                "а при долге КГД может приостановить операции по счетам. Если платёж "
                "прошёл на другой КБК — подайте заявление о зачёте.",
                stats["ledger_debt"]))
        if stats["ledger_penalty"] + stats["ledger_fine"] > 0:
            f.append(_finding(
                "LEDGER_PENALTY", "medium", "Начислены пени или штрафы",
                f"По лицевому счёту за {year} год пени {fmt_money(stats['ledger_penalty'])}, "
                f"штрафы {fmt_money(stats['ledger_fine'])}.",
                "Выясните, по какому налогу была просрочка, и настройте календарь "
                "сроков уплаты."))

        bank_tax = round(sum(t["amount"] for t in txs
                             if t["direction"] == "out" and t["category"] == "tax"), 2)
        stats["bank_tax_paid"] = bank_tax
        diff = bank_tax - stats["ledger_paid"]
        if abs(diff) > max(10 * mrp, 0.05 * max(bank_tax, stats["ledger_paid"])):
            f.append(_finding(
                "LEDGER_VS_BANK", "medium", "Уплата по банку не совпадает с лицевым счётом",
                f"По выписке банка на налоги и взносы ушло {fmt_money(bank_tax)}, "
                f"в лицевом счёте уплачено {fmt_money(stats['ledger_paid'])} "
                f"(разница {fmt_money(diff)}).",
                "Взносы (ОПВ, СО, ВОСМС) в лицевой счёт КНП могут не попадать — сравните "
                "только налоги. Если платёж не дошёл или ушёл на неверный КБК, "
                "обратитесь в УГД с платёжным поручением.", abs(diff)))

    return stats, f


# ------------------------------------------------------------ демо-данные
def demo_invoices(own_id: str, year: int) -> list[dict]:
    """ЭСФ вымышленной компании к ``demo_rows``: часть рисков заложена нарочно."""
    out = []

    def add(direction, d, cp_id, name, total, vat=0.0, status="active", late=0):
        turnover = date.fromisoformat(d) - timedelta(days=2)
        issued = turnover + timedelta(days=1 + late)
        seller, buyer = (cp_id, own_id) if direction == "in" else (own_id, cp_id)
        out.append({"reg_no": f"ESF-{year}-{len(out) + 1:05d}", "num": str(len(out) + 1),
                    "date": issued.isoformat(), "turnover_date": turnover.isoformat(),
                    "seller_id": seller, "buyer_id": buyer, "direction": direction,
                    "cp_id": cp_id, "counterparty": name, "total": float(total),
                    "vat": round(vat, 2), "status": status, "kind": "ordinary"})

    # Выписанные: покупателям-ТОО на сумму оплат; ИП Касымову — нет (риск).
    for r in demo_rows(year):
        if r["direction"] == "in" and r["counterparty"].startswith("ТОО"):
            add("out", r["date"], r["cp_id"], r["counterparty"], r["amount"],
                late=20 if r["date"][5:7] == "10" else 0)
    sup = make_id("10014001122")
    for m in range(1, 13):
        add("in", f"{year}-{m:02d}-05", sup, "ТОО «Сырьё Снаб»", 2_400_000, 2_400_000 * 16 / 116,
            status="revoked" if m == 6 else "active")
    for day in (17, 18, 19):
        add("in", f"{year}-06-{day}", "123456789012", "ТОО «Быстрый Сервис»", 1_900_000)
    add("in", f"{year}-02-20", make_id("11024005566"), "ТОО «Тень Снаб»", 4_500_000)
    return out


def demo_ledger(year: int) -> list[dict]:
    """Выписка из лицевого счёта к демо-компании (КБК и суммы — пример)."""
    simp, soc = ("101202", "Налог по упрощённой декларации (пример)"), \
        ("103101", "Социальный налог (пример)")
    rows = [
        (f"{year}-03-15", *simp, "accrued", 1_600_000, "Начислено по декларации"),
        (f"{year}-03-25", *simp, "paid", 1_000_000, "Уплата"),
        (f"{year}-04-30", *simp, "penalty", 13_356, "Начислена пеня"),
    ]
    for m in range(1, 13):
        rows.append((f"{year}-{m:02d}-20", *soc, "accrued", 95_000, "Начислено"))
        rows.append((f"{year}-{m:02d}-25", *soc, "paid", 95_000, "Уплата"))
    return [{"date": d, "kbk": k, "tax_name": n, "kind": kind, "amount": float(a), "note": note}
            for d, k, n, kind, a, note in rows]
