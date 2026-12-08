"""Тесты: python -m unittest test_taxaudit -v"""

import base64
import json
import threading
import unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

import llm as ai
import taxaudit as t

OWN = t.make_id("05054000111")
SUP = t.make_id("10014001122")
PERSON = t.make_id("90010130012")


class IdTests(unittest.TestCase):
    def test_checksum(self):
        self.assertTrue(t.check_bin_iin(OWN))
        self.assertFalse(t.check_bin_iin("123456789012"))
        self.assertFalse(t.check_bin_iin("12345"))
        bad = OWN[:11] + str((int(OWN[11]) + 1) % 10)
        self.assertFalse(t.check_bin_iin(bad))

    def test_kind(self):
        self.assertEqual(t.id_kind(OWN), "bin")      # пятая цифра 4
        self.assertEqual(t.id_kind(PERSON), "iin")   # седьмая цифра 3


class ParseTests(unittest.TestCase):
    def test_amount(self):
        self.assertEqual(t.parse_amount("1 234 567,89"), 1234567.89)
        self.assertEqual(t.parse_amount("1,234,567.89"), 1234567.89)
        self.assertEqual(t.parse_amount("-500"), -500)

    def test_1c(self):
        text = f"""1CClientBankExchange
ВерсияФормата=1.02
РасчСчет=KZ00ACC
СекцияДокумент=Платежное поручение
Номер=15
Дата=05.02.2026
Сумма=150000.00
ПлательщикБИН_ИИН={OWN}
Плательщик=ТОО Наше
ПолучательБИН_ИИН={SUP}
Получатель=ТОО Поставщик
НазначениеПлатежа=Оплата по договору № 5 за товар
КНП=710
КонецДокумента
СекцияДокумент=Платежное поручение
Номер=16
Дата=06.02.2026
Сумма=90000
ПлательщикБИН={SUP}
Плательщик1=ТОО Покупатель
ПолучательСчет=KZ00ACC
НазначениеПлатежа=Оплата по счёту 7, в т.ч. НДС
КонецДокумента
КонецФайла"""
        rows = t.parse_statement(text.encode("cp1251"), OWN)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["direction"], "out")
        self.assertEqual(rows[0]["cp_id"], SUP)
        self.assertEqual(rows[0]["knp"], "710")
        self.assertEqual(rows[1]["direction"], "in")
        self.assertEqual(rows[1]["counterparty"], "ТОО Покупатель")
        self.assertEqual(rows[1]["date"], "2026-02-06")

    def test_csv_debit_credit(self):
        text = ("Дата;Поступление;Списание;Контрагент;БИН/ИИН;Назначение\n"
                f"01.03.2026;1 000 000,00;;ТОО А;{SUP};Оплата по счёту 1\n"
                f"02.03.2026;;250000;ТОО А;{SUP};Возврат аванса\n")
        rows = t.parse_csv(text)
        self.assertEqual([r["direction"] for r in rows], ["in", "out"])
        self.assertEqual(rows[0]["amount"], 1_000_000)

    def test_csv_requires_header(self):
        with self.assertRaises(t.AuditError):
            t.parse_csv("a;b\n1;2\n")


class ClassifyTests(unittest.TestCase):
    def test_vat_mention_is_not_tax(self):
        self.assertEqual(t.classify("in", "Оплата за товар, в т.ч. НДС 16%")[0], "revenue")

    def test_keywords(self):
        self.assertEqual(t.classify("out", "Заработная плата за март")[0], "salary")
        self.assertEqual(t.classify("in", "Возврат займа")[0], "loan")
        self.assertEqual(t.classify("in", "Возврат излишне уплаченного налога")[0], "refund")
        self.assertEqual(t.classify("out", "Взносы", "010")[0], "tax")
        self.assertEqual(t.classify("out", "Перевод собственных средств")[0], "own")
        self.assertEqual(t.classify("out", "Оплата по счёту 5"), ("supplier", "default"))


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.a = t.Auditor(":memory:")
        self.c = self.a.save_company({"name": "Демо", "bin": OWN, "regime": "simplified"})
        self.a.import_rows(self.c["id"], t.demo_rows(2026))

    def codes(self, analysis):
        return {f["code"] for f in analysis["findings"]}

    def test_dedup(self):
        res = self.a.import_rows(self.c["id"], t.demo_rows(2026))
        self.assertEqual(res["added"], 0)

    def test_rules_on_demo(self):
        r = self.a.analyze(self.c["id"], 2026)
        self.assertEqual(r["risk"]["level"], "high")
        for code in ("VAT_THRESHOLD", "BAD_ID", "SPLIT", "GPH_REQUALIFY", "CASH",
                     "CIRCULAR", "INFLOW_INDIVIDUALS", "VAT_IN_PURPOSE"):
            self.assertIn(code, self.codes(r))
        self.assertAlmostEqual(r["tax"]["estimated_tax"], r["summary"]["income"] * 0.04, 2)

    def test_declaration_gap_and_penalty(self):
        self.a.save_declaration(self.c["id"], 2026, {
            "declared_income": "40 000 000", "declared_tax": "1600000",
            "paid_tax": "1000000", "due_date": "25.03.2026"})
        r = self.a.analyze(self.c["id"], 2026, today=date(2026, 4, 24))
        tax = r["tax"]
        self.assertGreater(tax["income_gap"], 0)
        self.assertEqual(tax["unpaid_declared"], 600_000)
        base = tax["tax_gap"] + 600_000
        expected = round(base * 1.25 * 0.1625 / 365 * 30, 2)
        self.assertEqual(tax["penalty_days"], 30)
        self.assertAlmostEqual(tax["penalty"], expected, 2)
        self.assertTrue({"DECL_INCOME_GAP", "DECL_TAX_GAP", "UNPAID"} <= self.codes(r))

    def test_reclassify_changes_income(self):
        r1 = self.a.analyze(self.c["id"], 2026)
        loan = next(x for x in self.a.transactions(self.c["id"], 2026)
                    if x["purpose"] == "Перечисление денег")
        self.a.set_category(loan["id"], "loan")
        r2 = self.a.analyze(self.c["id"], 2026)
        self.assertEqual(r1["summary"]["income"] - r2["summary"]["income"], loan["amount"])
        self.assertNotIn("INFLOW_INDIVIDUALS", self.codes(r2))

    def test_watchlist_and_settings(self):
        sup = t.make_id("10014001122")
        self.a.set_watchlist(self.c["id"], f"{sup} бездействующий\nмусор")
        self.assertIn("WATCHLIST", self.codes(self.a.analyze(self.c["id"], 2026)))
        self.a.save_settings({"law": {"vat_threshold_mrp": 1_000_000}})
        self.assertNotIn("VAT_THRESHOLD", self.codes(self.a.analyze(self.c["id"], 2026)))
        with self.assertRaises(t.AuditError):
            self.a.save_settings({"law": {"mrp": "abc"}})

    def test_vat_payer_and_regime_limit(self):
        self.a.save_company({**self.c, "vat_payer": True})
        self.a.save_settings({"law": {"simplified_limit_mrp": 1000}})
        codes = self.codes(self.a.analyze(self.c["id"], 2026))
        self.assertNotIn("VAT_THRESHOLD", codes)
        self.assertIn("LIMIT_SIMPLIFIED", codes)

    def test_import_file_and_csv_export(self):
        csv_text = "Дата;Сумма;Контрагент;Назначение\n01.05.2026;-1000;ТОО Б;Комиссия банка\n"
        res = self.a.import_file(self.c["id"], base64.b64encode(csv_text.encode()).decode())
        self.assertEqual(res["added"], 1)
        out = t.findings_csv(self.a.analyze(self.c["id"], 2026))
        self.assertIn("Уровень", out)

    def test_bad_company_bin(self):
        with self.assertRaises(t.AuditError):
            self.a.save_company({"name": "X", "bin": "123456789012"})


class MaskerTests(unittest.TestCase):
    def test_roundtrip(self):
        m = ai.Masker(True)
        alias = m.name("ТОО «Сырьё Снаб»", SUP)
        self.assertEqual(alias, "Контрагент 1")
        masked = m.text(f"Оплата ТОО «Сырьё Снаб» БИН {SUP}")
        self.assertNotIn("Сырьё", masked)
        self.assertNotIn(SUP, masked)
        self.assertEqual(m.unmask("Риск: Контрагент 1"), "Риск: ТОО «Сырьё Снаб»")
        # короткое написание в вопросе пользователя тоже скрывается
        self.assertEqual(m.text("Что с поставщиком сырьё снаб?"), "Что с поставщиком Контрагент 1?")

    def test_unmask_many(self):
        m = ai.Masker(True)
        for i in range(12):
            m.name(f"ТОО «Фирма {i}»", t.make_id(f"1001400{i:04d}"))
        self.assertEqual(m.unmask("Контрагент 12 и Контрагент 1"),
                         "ТОО «Фирма 11» и ТОО «Фирма 0»")


class FakeLLM(BaseHTTPRequestHandler):
    """OpenAI-совместимый сервер, отвечающий по содержимому запроса."""
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeLLM.seen.append(body)
        prompt = body["messages"][-1]["content"]
        if "JSON-массивом" in prompt:
            ids = [int(line.split(" | ")[0]) for line in prompt.splitlines()
                   if " | " in line and line.split(" | ")[0].isdigit()]
            text = json.dumps([{"id": i, "category": "other"} for i in ids[:2]])
        else:
            text = "<think>…</think>## Общая оценка\nКонтрагент 1 — высокий риск."
        data = json.dumps({"choices": [{"message": {"content": text}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class LLMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeLLM)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        self.a = t.Auditor(":memory:")
        self.c = self.a.save_company({"name": "Демо", "bin": OWN})
        self.a.import_rows(self.c["id"], t.demo_rows(2026))
        port = self.srv.server_address[1]
        self.llm = ai.LLM({"llm_provider": "openai", "llm_base_url": f"http://127.0.0.1:{port}/v1",
                           "llm_model": "test", "llm_mask": "1"})

    def test_local_server_not_masked(self):
        self.assertFalse(self.llm.mask)

    def test_report_and_classify(self):
        analysis = self.a.analyze(self.c["id"], 2026)
        txs = self.a.transactions(self.c["id"], 2026)
        text = ai.report(self.llm, analysis, txs)
        self.assertTrue(text.startswith("## Общая оценка"))  # <think> вырезан
        res = ai.classify(self.llm, [x for x in txs if x["category_source"] == "default"][:10])
        self.assertEqual(len(res), 2)
        self.assertTrue(all(v == "other" for v in res.values()))

    def test_cloud_masks(self):
        self.llm.mask = True
        analysis = self.a.analyze(self.c["id"], 2026)
        FakeLLM.seen.clear()
        ai.report(self.llm, analysis, self.a.transactions(self.c["id"], 2026))
        sent = json.dumps(FakeLLM.seen[-1], ensure_ascii=False)
        self.assertNotIn("Сырьё Снаб", sent)
        self.assertNotIn(SUP, sent)

    def test_none_provider(self):
        with self.assertRaises(t.AuditError):
            ai.LLM({"llm_provider": "none"}).chat([{"role": "user", "content": "x"}])


# ------------------------------------------------------------ ЭСФ и КНП
import io as _io
import zipfile as _zip

import kgd


def make_xlsx(rows) -> bytes:
    """Минимальный .xlsx: строки — в общей таблице, числа — числами."""
    strings, xml_rows = [], []
    for r, row in enumerate(rows, 1):
        cells = []
        for c, v in enumerate(row):
            ref = chr(65 + c) + str(r)
            if isinstance(v, (int, float)):
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            else:
                strings.append(v)
                cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
        xml_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    buf = _io.BytesIO()
    with _zip.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml", f'<sst {ns}>' + "".join(
            f"<si><t>{x}</t></si>" for x in strings) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml",
                   f'<worksheet {ns}><sheetData>{"".join(xml_rows)}</sheetData></worksheet>')
    return buf.getvalue()


ESF_XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<invoiceInfoList>
 <invoiceInfo>
  <registrationNumber>ESF-1</registrationNumber>
  <invoiceStatus>DELIVERED</invoiceStatus>
  <invoice xmlns:v2="v2.esf">
   <date>10.02.2026</date><num>7</num><turnoverDate>05.02.2026</turnoverDate>
   <invoiceType>ORDINARY_INVOICE</invoiceType>
   <sellers><seller><tin>{SUP}</tin><name>ТОО «Скрытый Поставщик»</name></seller></sellers>
   <customers><customer><tin>{OWN}</tin><name>ТОО Наше</name></customer></customers>
   <productSet><totalPriceWithTax>1160000</totalPriceWithTax><totalNdsAmount>160000</totalNdsAmount></productSet>
  </invoice>
 </invoiceInfo>
 <invoiceInfo>
  <registrationNumber>ESF-2</registrationNumber>
  <invoiceStatus>REVOKED</invoiceStatus>
  <invoiceBody>&lt;invoice&gt;&lt;date&gt;01.03.2026&lt;/date&gt;&lt;num&gt;8&lt;/num&gt;&lt;sellers&gt;&lt;seller&gt;&lt;tin&gt;{OWN}&lt;/tin&gt;&lt;/seller&gt;&lt;/sellers&gt;&lt;customers&gt;&lt;customer&gt;&lt;tin&gt;{PERSON}&lt;/tin&gt;&lt;name&gt;Покупатель&lt;/name&gt;&lt;/customer&gt;&lt;/customers&gt;&lt;productSet&gt;&lt;totalPriceWithoutTax&gt;500&lt;/totalPriceWithoutTax&gt;&lt;totalNdsAmount&gt;80&lt;/totalNdsAmount&gt;&lt;/productSet&gt;&lt;/invoice&gt;</invoiceBody>
 </invoiceInfo>
</invoiceInfoList>"""


class EsfTests(unittest.TestCase):
    def test_xml(self):
        items, foreign = kgd.parse_esf(ESF_XML.encode(), OWN)
        self.assertEqual(foreign, 0)
        a, b = items
        self.assertEqual((a["direction"], a["cp_id"], a["reg_no"]), ("in", SUP, "ESF-1"))
        self.assertEqual((a["total"], a["vat"], a["turnover_date"]), (1160000, 160000, "2026-02-05"))
        self.assertEqual((b["direction"], b["status"], b["total"]), ("out", "revoked", 580))

    def test_xml_rejects_doctype(self):
        with self.assertRaises(t.AuditError):
            kgd.parse_esf(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x/>', OWN)

    def test_xlsx_journal(self):
        raw = make_xlsx([
            ["Журнал ЭСФ за период"],
            ["Регистрационный номер", "Дата выписки", "Дата совершения оборота",
             "ИИН/БИН поставщика", "Наименование поставщика", "ИИН/БИН получателя",
             "Наименование получателя", "Стоимость без НДС", "Сумма НДС",
             "Стоимость с НДС", "Статус"],
            ["R-1", 46063, "01.02.2026", OWN, "ТОО Наше", SUP, "ТОО Покупатель",
             1000, 160, 1160, "Доставлен"],
            ["R-2", "12.02.2026", "11.02.2026", SUP, "ТОО Поставщик", OWN, "ТОО Наше",
             500, 80, 580, "Отозван"],
            ["R-3", "12.02.2026", "11.02.2026", SUP, "ТОО Поставщик", PERSON, "Чужой",
             1, 0, 1, ""],
            ["Итого", "", "", "", "", "", "", "", "", 1741, ""],
        ])
        items, foreign = kgd.parse_esf(raw, OWN)
        self.assertEqual(foreign, 1)
        self.assertEqual([i["direction"] for i in items], ["out", "in"])
        self.assertEqual(items[0]["date"], "2026-02-10")  # дата числом Excel
        self.assertEqual(items[1]["status"], "revoked")
        self.assertEqual(items[0]["vat"], 160)

    def test_needs_company_bin(self):
        with self.assertRaises(t.AuditError):
            kgd.parse_esf(ESF_XML.encode(), "")

    def test_bank_statement_xlsx(self):
        raw = make_xlsx([["Дата", "Сумма", "Контрагент", "Назначение"],
                         ["01.05.2026", -1000, "ТОО Б", "Комиссия банка"]])
        rows = t.parse_statement(raw)
        self.assertEqual((rows[0]["direction"], rows[0]["amount"]), ("out", 1000))


class LedgerTests(unittest.TestCase):
    def test_operations(self):
        text = ("Выписка из лицевого счёта\n"
                "КБК;Наименование;Дата операции;Вид операции;Сумма\n"
                "101202;Налог;15.03.2026;Начисление по ФНО 910.00;1 000 000\n"
                ";;25.03.2026;Уплата;600 000\n"
                ";;25.03.2026;Уплата;600 000\n"
                ";;30.04.2026;Начисление пени;5 000\n")
        rows = kgd.parse_ledger(text.encode("cp1251"))
        self.assertEqual([r["kind"] for r in rows], ["accrued", "paid", "paid", "penalty"])
        self.assertTrue(all(r["kbk"] == "101202" for r in rows))
        a = t.Auditor(":memory:")
        c = a.save_company({"name": "X", "bin": OWN})
        b64 = base64.b64encode(text.encode()).decode()
        self.assertEqual(a.import_ledger(c["id"], b64)["added"], 4)  # две одинаковые уплаты
        self.assertEqual(a.import_ledger(c["id"], b64)["added"], 0)

    def test_columns(self):
        raw = make_xlsx([["Дата", "КБК", "Начислено", "Уплачено", "Начислено пени"],
                         ["20.01.2026", "103101", 95000, 0, 0],
                         ["25.01.2026", "103101", 0, 95000, 120]])
        rows = kgd.parse_ledger(raw)
        self.assertEqual([(r["kind"], r["amount"]) for r in rows],
                         [("accrued", 95000), ("paid", 95000), ("penalty", 120)])


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        self.a = t.Auditor(":memory:")
        self.c = self.a.load_demo(2026)["company"]

    def test_demo_findings(self):
        r = self.a.analyze(self.c["id"], 2026, today=date(2026, 12, 8))
        codes = {f["code"] for f in r["findings"]}
        for code in ("ESF_REVOKED", "PAID_NO_ESF", "ESF_NOT_PAID", "SALES_NO_ESF",
                     "ESF_WATCHLIST", "ESF_LATE", "LEDGER_DEBT", "LEDGER_PENALTY"):
            self.assertIn(code, codes)
        rc = r["reconcile"]
        self.assertEqual(rc["ledger_debt"], 613_356)
        self.assertEqual(rc["esf_inactive"], 1)
        # физлицо по ГПХ ЭСФ не выписывает — его в «платежах без ЭСФ» нет
        paid = next(f for f in r["findings"] if f["code"] == "PAID_NO_ESF")
        self.assertNotIn("Ахметов", paid["details"])

    def test_reimport_updates_status(self):
        items = kgd.demo_invoices(self.c["bin"], 2026)
        rev = next(i for i in items if i["status"] == "revoked")
        rev["status"] = "active"
        res = self.a.import_esf_items(self.c["id"], items)
        self.assertEqual((res["added"], res["updated"]), (0, 1))
        r = self.a.analyze(self.c["id"], 2026, today=date(2026, 12, 8))
        self.assertNotIn("ESF_REVOKED", {f["code"] for f in r["findings"]})

    def test_esf_over_declaration(self):
        self.a.save_declaration(self.c["id"], 2026, {"declared_income": 1_000_000})
        r = self.a.analyze(self.c["id"], 2026, today=date(2026, 12, 8))
        self.assertIn("ESF_OVER_DECL", {f["code"] for f in r["findings"]})

    def test_esf_names_masked_for_ai(self):
        r = self.a.analyze(self.c["id"], 2026)
        msgs = ai.report_messages(r, self.a.transactions(self.c["id"], 2026), ai.Masker(True))
        sent = json.dumps(msgs, ensure_ascii=False)
        for name in ("Тень Снаб", "Быстрый Сервис", "Сырьё Снаб", "Альфа Трейд"):
            self.assertNotIn(name, sent)
        self.assertIn("Лицевой счёт", sent)


class NoticeTests(unittest.TestCase):
    def setUp(self):
        self.a = t.Auditor(":memory:")
        self.c = self.a.load_demo(2026)["company"]
        self.r = self.a.analyze(self.c["id"], 2026, today=date(2026, 12, 8))

    def test_predict_demo(self):
        n = self.r["notices"]
        codes = {i["code"]: i for i in n["items"]}
        for code in ("N_VAT_REGISTRATION", "N_TURNOVER_GAP", "N_VAT_CREDIT", "N_DEBT"):
            self.assertEqual(codes[code]["probability"], "high")
        self.assertEqual(n["audit_risk"], "high")
        self.assertTrue(codes["N_VAT_CREDIT"]["tx_ids"])
        # уведомления — раньше вопросов при проверке
        kinds = [i["kind"] for i in n["items"]]
        self.assertEqual(kinds, sorted(kinds, key=lambda k: k == "audit"))

    def test_clean_company(self):
        c = self.a.save_company({"name": "Чистая", "bin": SUP})
        self.a.import_rows(c["id"], [{"date": "2026-01-10", "amount": 100000.0, "direction": "in",
                                      "counterparty": "ТОО А", "cp_id": OWN,
                                      "purpose": "Оплата по договору № 1 от 01.01.2026"}])
        n = self.a.analyze(c["id"], 2026)["notices"]
        self.assertEqual((n["items"], n["audit_risk"]), ([], "low"))

    def test_notice_prompt_masks_company_and_received_text(self):
        notice = next(i for i in self.r["notices"]["items"] if i["code"] == "N_VAT_CREDIT")
        m = ai.Masker(True)
        received = (f"Уведомление № 77 от 01.12.2026. ТОО «Демо Казахстан», БИН {self.c['bin']}. "
                    "По ЭСФ ТОО «Быстрый Сервис» НДС исключить из зачёта.")
        msgs = ai.notice_messages(self.r, self.a.transactions(self.c["id"], 2026), notice,
                                  received, m)
        sent = msgs[0]["content"]
        for leak in ("Демо Казахстан", "Быстрый Сервис", self.c["bin"]):
            self.assertNotIn(leak, sent)
        self.assertIn("Уведомление № 77", sent)
        self.assertIn("ПРОГНОЗНОЕ УВЕДОМЛЕНИЕ", sent)
        self.assertEqual(m.unmask("Ответ от [Компания]"), "Ответ от ТОО «Демо Казахстан»")
        with self.assertRaises(t.AuditError):
            ai.notice_messages(self.r, [], None, "  ", ai.Masker(True))


class PortfolioTests(unittest.TestCase):
    def test_portfolio(self):
        a = t.Auditor(":memory:")
        a.load_demo(2026)
        a.save_company({"name": "ИП Новый", "bin": PERSON, "entity_type": "ip"})
        p = a.portfolio(2026, today=date(2026, 12, 8))
        first, second = p["companies"]
        self.assertEqual(first["risk"]["level"], "high")          # рискованные — сверху
        self.assertEqual(first["debt"], 613_356)
        self.assertTrue(first["notices"])
        self.assertEqual([x["code"] for x in second["todo"]],
                         ["no_bank", "no_esf", "no_ledger", "no_decl"])
        self.assertEqual(p["totals"]["companies"], 2)
        self.assertEqual(p["totals"]["need_data"], 1)

    def test_stale_bank(self):
        a = t.Auditor(":memory:")
        c = a.save_company({"name": "X", "bin": OWN})
        a.import_rows(c["id"], [{"date": "2026-01-10", "amount": 1000.0, "direction": "in",
                                 "counterparty": "", "cp_id": "", "purpose": "Оплата № 1"}])
        p = a.portfolio(2026, today=date(2026, 6, 1))
        self.assertEqual(p["companies"][0]["todo"][0], {"code": "stale_bank", "date": "2026-01-10"})


class LangTests(unittest.TestCase):
    def test_with_lang(self):
        msgs = [{"role": "user", "content": "вопрос"}]
        self.assertIs(ai.with_lang(msgs, "ru"), msgs)
        kk = ai.with_lang(msgs, "kk")
        self.assertIn("казахском", kk[-1]["content"])
        self.assertEqual(msgs[0]["content"], "вопрос")  # исходник не меняется


if __name__ == "__main__":
    unittest.main()
