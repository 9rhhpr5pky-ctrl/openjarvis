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


if __name__ == "__main__":
    unittest.main()
