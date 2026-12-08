"""ИИ-помощник налогового аудита: заключение, вопросы по данным, разбор платежей.

Провайдеры (выбираются в настройках):
- ``none``      — без ИИ, работают только правила;
- ``openai``    — любой OpenAI-совместимый сервер: Ollama, OpenJarvis
                  (``jarvis serve``), LM Studio, vLLM. Данные не покидают ваш
                  компьютер, если сервер локальный. Ключ (если нужен) —
                  переменная окружения ``LLM_API_KEY``;
- ``anthropic`` — Claude через официальный SDK (``pip install anthropic``).
                  Ключ — ``ANTHROPIC_API_KEY`` или вход ``ant auth login``.

При отправке во внешний сервис названия контрагентов и БИН/ИИН можно
заменить псевдонимами («Контрагент 1») — ответ возвращается с настоящими
названиями.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from urllib.parse import urlparse

from taxaudit import CATEGORIES, AuditError, fmt_money

SYSTEM_PROMPT = """Ты — налоговый консультант и аудитор в Республике Казахстан.
Помогаешь компании или ИП провести самопроверку перед налоговой проверкой КГД.
Опирайся на Налоговый кодекс РК в редакции, действующей с 1 января 2026 года,
Кодекс об административных правонарушениях РК и практику КГД.

Правила:
- Пиши по-русски, ясно и по делу, для бухгалтера и руководителя.
- Опирайся только на переданные данные. Не выдумывай операции, суммы и факты.
  Если данных не хватает для вывода — скажи, каких именно.
- Ссылаясь на нормы, называй статью, только если уверен в номере; иначе
  описывай норму словами.
- Суммы — в тенге. Расчёты программы — оценка по банковской выписке, а не
  по учётным регистрам; учитывай это в выводах.
- Это самопроверка, а не юридическое заключение: в конце предложи, что
  проверить со специалистом."""


# ------------------------------------------------------------- маскировка
class Masker:
    """Заменяет названия и БИН/ИИН псевдонимами и возвращает их обратно."""

    def __init__(self, enabled: bool):
        self.enabled = enabled
        self.forward: dict[str, str] = {}   # вариант написания → псевдоним
        self.ids: dict[str, str] = {}       # БИН/ИИН или название → псевдоним
        self.real: dict[str, str] = {}      # псевдоним → настоящее название

    def name(self, name: str, cp_id: str = "") -> str:
        if not self.enabled:
            return f"{name} (БИН/ИИН {cp_id})" if cp_id else name
        key = cp_id or name
        if not key:
            return "—"
        if key not in self.ids:
            self.ids[key] = f"Контрагент {len(self.ids) + 1}"
            self.real[self.ids[key]] = name or key
            for variant in _name_variants(name):
                self.forward.setdefault(variant, self.ids[key])
        return self.ids[key]

    def text(self, s: str) -> str:
        if not self.enabled:
            return s
        for real, alias in sorted(self.forward.items(), key=lambda x: -len(x[0])):
            s = re.sub(re.escape(real), alias, s, flags=re.I)
        return re.sub(r"\b\d{12}\b", "[БИН/ИИН]", s)

    def unmask(self, s: str) -> str:
        if not self.enabled:
            return s
        # «Контрагент 12» раньше «Контрагент 1», чтобы не задеть часть номера.
        for alias in sorted(self.real, key=len, reverse=True):
            s = re.sub(re.escape(alias) + r"(?!\d)", lambda _m, a=alias: self.real[a], s)
        return s


_LEGAL_FORM = re.compile(r"^(тоо|ип|ао|пао|нао|оо|ксп|по|чп|llp|llc|ltd)\s+", re.I)


def _name_variants(name: str) -> set[str]:
    """Полное название и короткие формы: без ТОО/ИП и кавычек, текст в «»."""
    name = (name or "").strip()
    out = {name}
    inner = re.findall(r"[«\"“](.+?)[»\"”]", name)
    out.update(inner)
    bare = _LEGAL_FORM.sub("", name).strip(" «»\"“”")
    out.add(bare)
    return {v for v in out if len(v) >= 4}


# --------------------------------------------------------------- провайдеры
class LLM:
    def __init__(self, settings: dict):
        self.provider = settings.get("llm_provider", "none")
        self.base_url = settings.get("llm_base_url", "").rstrip("/")
        self.model = settings.get("llm_model", "")
        self.anthropic_model = settings.get("anthropic_model") or "claude-opus-5-5"
        local = urlparse(self.base_url).hostname in ("localhost", "127.0.0.1", "::1")
        # Маскируем всегда для облака, если пользователь не отключил явно.
        self.mask = settings.get("llm_mask", "1") == "1" and not (
            self.provider == "openai" and local)

    @property
    def label(self) -> str:
        if self.provider == "anthropic":
            return f"Claude ({self.anthropic_model})"
        if self.provider == "openai":
            return f"{self.model} @ {self.base_url}"
        return "без ИИ"

    def chat(self, messages: list[dict], effort: str = "medium",
             max_tokens: int = 8000) -> str:
        if self.provider == "none":
            raise AuditError("ИИ не настроен: выберите провайдера в «Настройках»")
        if self.provider == "anthropic":
            return self._anthropic(messages, effort, max_tokens)
        return self._openai(messages, max_tokens)

    def _openai(self, messages: list[dict], max_tokens: int) -> str:
        if not self.base_url or not self.model:
            raise AuditError("Укажите адрес сервера и модель в «Настройках»")
        body = {"model": self.model, "max_tokens": max_tokens, "stream": False,
                "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *messages]}
        headers = {"Content-Type": "application/json"}
        if os.environ.get("LLM_API_KEY"):
            headers["Authorization"] = "Bearer " + os.environ["LLM_API_KEY"]
        req = urllib.request.Request(self.base_url + "/chat/completions",
                                     data=json.dumps(body).encode(), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                data = json.loads(r.read())
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            raise AuditError(f"ИИ-сервер ответил ошибкой {e.code}: {detail}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            raise AuditError(f"Нет связи с ИИ-сервером {self.base_url}: {e}. "
                             "Запущены ли Ollama / jarvis serve?") from None
        choices = data.get("choices") or []
        if not choices:
            raise AuditError("ИИ-сервер вернул пустой ответ")
        text = (choices[0].get("message") or {}).get("content") or ""
        # Модели с рассуждениями (qwen3, deepseek-r1) пишут <think>…</think>
        return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()

    def _anthropic(self, messages: list[dict], effort: str, max_tokens: int) -> str:
        try:
            import anthropic
        except ImportError:
            raise AuditError("Для Claude установите SDK: pip install anthropic") from None
        client = anthropic.Anthropic()
        try:
            # Длинные ответы — через стрим, чтобы не упереться в таймаут HTTP.
            with client.beta.messages.stream(
                model=self.anthropic_model,
                max_tokens=max_tokens,
                system=SYSTEM_PROMPT,
                messages=messages,
                output_config={"effort": effort},
                # Если модель отклонит запрос, API сам повторит его на запасной.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                msg = stream.get_final_message()
        except anthropic.AuthenticationError:
            raise AuditError("Claude: нет доступа. Задайте ANTHROPIC_API_KEY "
                             "или выполните ant auth login") from None
        except anthropic.RateLimitError:
            raise AuditError("Claude: превышен лимит запросов, попробуйте позже") from None
        except anthropic.APIStatusError as e:
            raise AuditError(f"Claude: ошибка API {e.status_code}: {e.message}") from None
        except anthropic.APIConnectionError:
            raise AuditError("Claude: нет связи с API") from None
        if msg.stop_reason == "refusal":
            raise AuditError("Claude отказался отвечать на этот запрос")
        text = "".join(b.text for b in msg.content if b.type == "text").strip()
        if msg.stop_reason == "max_tokens":
            text += "\n\n_(ответ обрезан по длине)_"
        return text


# ---------------------------------------------------------- подготовка данных
def analysis_brief(a: dict, m: Masker, top_n: int = 25) -> str:
    """Компактная сводка анализа для модели."""
    c, s, t = a["company"], a["summary"], a["tax"]
    for cp in s["counterparties"][:top_n]:  # крупные — первыми номерами
        m.name(cp["name"], cp["cp_id"])
    for name, cp_id in a.get("parties", []):
        m.name(name, cp_id)
    lines = [
        f"Налогоплательщик: {'ТОО/юрлицо' if c['entity_type'] == 'too' else 'ИП'}, "
        f"режим: {t['regime_label']}, плательщик НДС: {'да' if c['vat_payer'] else 'нет'}.",
        f"Период: {a['year']} год. Операций в выписке: {s['count']}.",
        f"Поступления: {fmt_money(s['total_in'])}, из них выручка: {fmt_money(s['income'])}. "
        f"Списания: {fmt_money(s['total_out'])}.",
        f"Параметры: МРП {a['law']['mrp']:.0f} ₸, НДС {a['law']['vat_rate']}%, порог НДС "
        f"{fmt_money(t['vat_threshold'])}, базовая ставка НБРК {a['law']['nbrk_base_rate']}%.",
    ]
    if t.get("estimated_tax") is not None:
        lines.append(f"Оценка налога: {fmt_money(t['estimated_tax'])} по ставке {t['rate']}%. "
                     f"{t['note']}")
    d = a["declaration"]
    if d.get("declared_income") is not None:
        lines.append(f"Декларация: доход {fmt_money(d['declared_income'])}, налог "
                     f"{fmt_money(d['declared_tax'] or 0)}, уплачено {fmt_money(d['paid_tax'] or 0)}.")
    lines.append("\nПо категориям:")
    for k, v in sorted(s["by_category"].items(), key=lambda x: -(x[1]["in"] + x[1]["out"])):
        lines.append(f"- {v['label']}: поступило {fmt_money(v['in'])}, списано "
                     f"{fmt_money(v['out'])} ({v['count']} оп.)")
    lines.append(f"\nКрупнейшие контрагенты (до {top_n}):")
    for cp in s["counterparties"][:top_n]:
        lines.append(f"- {m.name(cp['name'], cp['cp_id'])}: получено {fmt_money(cp['in'])}, "
                     f"перечислено {fmt_money(cp['out'])}, операций {cp['count']}")
    r = a.get("reconcile") or {}
    if r.get("has_esf"):
        lines.append(
            f"\nЭСФ за год: выписано {r['esf_out_count']} на {fmt_money(r['esf_out_total'])} "
            f"(НДС {fmt_money(r['esf_out_vat'])}), получено {r['esf_in_count']} на "
            f"{fmt_money(r['esf_in_total'])} (НДС {fmt_money(r['esf_in_vat'])}), "
            f"недействующих {r['esf_inactive']}.")
    if r.get("has_ledger"):
        lines.append("Лицевой счёт (КБК: начислено / уплачено / пеня / штраф / долг):")
        for x in r["ledger"]:
            lines.append(f"- {x['kbk']} {x['tax_name']}: {fmt_money(x['accrued'])} / "
                         f"{fmt_money(x['paid'])} / {fmt_money(x['penalty'])} / "
                         f"{fmt_money(x['fine'])} / {fmt_money(x['debt'])}")
        lines.append(f"Уплачено налогов и взносов по банку: {fmt_money(r['bank_tax_paid'])}.")
    lines.append(f"\nРиски, найденные правилами (общий уровень: {a['risk']['label']}):")
    if not a["findings"]:
        lines.append("- не найдено")
    for f in a["findings"]:
        lines.append(f"- [{f['severity']}] {f['title']}. {f['details']}")
    return m.text("\n".join(lines))


def tx_lines(txs: list[dict], m: Masker) -> str:
    return "\n".join(
        f"{t['id']} | {t['date']} | {'+' if t['direction'] == 'in' else '-'}{t['amount']:.0f} | "
        f"{m.name(t['counterparty'], t['cp_id'])} | КНП {t['knp'] or '—'} | "
        f"{m.text(t['purpose'])} | {CATEGORIES.get(t['category'], t['category'])}"
        for t in txs)


# ------------------------------------------------------------------ задачи
# Каждая задача разделена на сборку запроса (*_messages) и разбор ответа,
# чтобы веб-демо могло отправлять те же запросы своим способом.

def report_messages(analysis: dict, txs: list[dict], m: Masker) -> list[dict]:
    flagged = {i for f in analysis["findings"] for i in f["tx_ids"]}
    sample = [t for t in txs if t["id"] in flagged][:80]
    prompt = f"""Подготовь заключение по самопроверке налоговых рисков.

ДАННЫЕ
{analysis_brief(analysis, m)}

ОПЕРАЦИИ, ПОПАВШИЕ ПОД ПРАВИЛА (id | дата | сумма | контрагент | КНП | назначение | категория):
{tx_lines(sample, m) or '—'}

СТРУКТУРА ОТВЕТА (Markdown):
## Общая оценка
Уровень риска и 2–3 предложения, почему.
## Ключевые риски
По каждому значимому риску: суть, на что обратит внимание КГД, возможные
последствия (доначисление, пеня, штраф, исключение из вычетов), насколько он
реален с учётом данных. Объединяй похожие. Если правило, вероятно, сработало
ложно — так и скажи.
## Что сделать до проверки
Нумерованный план: конкретные действия и документы (договоры, акты, ЭСФ,
авансовые отчёты, дополнительная декларация и т.п.), по приоритету.
## Чего не хватает для точного вывода
Какие данные или документы стоит добавить."""
    return [{"role": "user", "content": prompt}]


LANG_NOTE = {
    "kk": ("\n\nЯЗЫК ОТВЕТА: пиши весь ответ на казахском языке (қазақ тілінде), "
           "литературно и по-деловому. Налоговые термины — как в казахской редакции "
           "Налогового кодекса РК (ҚҚС, КТС, ЖТС, ЭШФ, өсімпұл, айыппұл, хабарлама); "
           "при первом упоминании термина в скобках дай русский вариант."),
}


def with_lang(msgs: list[dict], lang: str | None) -> list[dict]:
    """Попросить ответ на нужном языке (по умолчанию — русский)."""
    note = LANG_NOTE.get(lang or "ru")
    if not note:
        return msgs
    out = [dict(x) for x in msgs]
    out[-1]["content"] += note
    return out


def report(llm: LLM, analysis: dict, txs: list[dict], lang: str = "ru") -> str:
    m = Masker(llm.mask)
    return m.unmask(llm.chat(with_lang(report_messages(analysis, txs, m), lang),
                             effort="high", max_tokens=16000))


def ask_messages(analysis: dict, txs: list[dict], question: str,
                 history: list[dict] | None, m: Masker) -> list[dict]:
    question = (question or "").strip()
    if not question:
        raise AuditError("Введите вопрос")
    brief = analysis_brief(analysis, m)
    # Операции по упомянутым контрагентам или словам — чтобы модель видела детали.
    words = [w for w in re.findall(r"[\wА-Яа-яЁё]{4,}", question.lower())]
    related = [t for t in txs if any(w in (t["counterparty"] + " " + t["purpose"]).lower()
                                     for w in words)][:150]
    if not related:
        related = sorted(txs, key=lambda t: -t["amount"])[:60]
    context = (f"ДАННЫЕ КОМПАНИИ\n{brief}\n\nОПЕРАЦИИ (id | дата | сумма | контрагент | КНП | "
               f"назначение | категория):\n{tx_lines(related, m)}")
    msgs = [{"role": "user", "content": context},
            {"role": "assistant", "content": "Данные получил. Задавайте вопрос."}]
    for h in (history or [])[-8:]:
        if h.get("role") in ("user", "assistant") and isinstance(h.get("content"), str):
            msgs.append({"role": h["role"], "content": m.text(h["content"])[:4000]})
    msgs.append({"role": "user", "content": m.text(question)[:4000]})
    return msgs


def notice_messages(analysis: dict, txs: list[dict], notice: dict | None,
                    received: str, m: Masker) -> list[dict]:
    """Черновик ответа на уведомление КГД: прогнозное или пришедшее (текст)."""
    from notices import notice_brief
    received = (received or "").strip()
    if not notice and not received:
        raise AuditError("Выберите уведомление или вставьте его текст")
    c = analysis["company"]
    if m.enabled and c["name"]:  # своё название тоже скрываем
        m.real["[Компания]"] = c["name"]
        for variant in _name_variants(c["name"]):
            m.forward.setdefault(variant, "[Компания]")
    brief = analysis_brief(analysis, m)
    ids = set(notice["tx_ids"]) if notice else set()
    related = [t for t in txs if t["id"] in ids][:80]
    parts = [f"ДАННЫЕ КОМПАНИИ\n{brief}"]
    if notice:
        parts.append("ПРОГНОЗНОЕ УВЕДОМЛЕНИЕ (по данным самой компании)\n" + notice_brief(notice))
    if received:
        parts.append("ТЕКСТ ПОЛУЧЕННОГО УВЕДОМЛЕНИЯ\n" + received[:12000])
    if related:
        parts.append("ОПЕРАЦИИ ПО ЭТОМУ РИСКУ (id | дата | сумма | контрагент | КНП | назначение | "
                     "категория):\n" + tx_lines(related, m))
    parts.append(f"""ЗАДАЧА
Подготовь ответ налогоплательщика в орган государственных доходов.
1. «## Оценка» — 3–5 предложений: обосновано ли требование по нашим данным,
   что лучше: устранить нарушение (дополнительная декларация, уплата) или
   представить пояснение, и почему.
2. «## Черновик ответа» — официальное письмо на русском языке: шапка (в УГД по
   месту регистрации; от {c["name"] or "[Компания]"}, БИН [БИН]), ссылка на уведомление
   (№ [номер] от [дата]), позиция по каждому пункту, ссылки на нормы Налогового
   кодекса РК только если уверен в номере статьи (иначе — по смыслу, без номера),
   перечень приложений, подпись руководителя. Места для данных, которых нет,
   оставь в квадратных скобках.
3. «## Документы к ответу» — список, что собрать и приложить.
4. «## Сроки и риски» — что будет, если не ответить в срок; срок бери из текста
   уведомления, если он есть.
Не выдумывай факты, суммы и даты, которых нет в данных.""")
    return [{"role": "user", "content": m.text("\n\n".join(parts))}]


def notice_reply(llm: LLM, analysis: dict, txs: list[dict], notice: dict | None,
                 received: str = "", lang: str = "ru") -> str:
    m = Masker(llm.mask)
    msgs = with_lang(notice_messages(analysis, txs, notice, received, m), lang)
    return m.unmask(llm.chat(msgs, effort="high", max_tokens=16000))


def ask(llm: LLM, analysis: dict, txs: list[dict], question: str,
        history: list[dict] | None = None, lang: str = "ru") -> str:
    m = Masker(llm.mask)
    msgs = with_lang(ask_messages(analysis, txs, question, history, m), lang)
    return m.unmask(llm.chat(msgs, effort="medium", max_tokens=8000))


def classify_messages(part: list[dict], m: Masker) -> list[dict]:
    cats = ", ".join(f"{k} — {v}" for k, v in CATEGORIES.items())
    prompt = f"""Определи категорию каждой банковской операции.
Категории: {cats}.
«+» — поступление, «-» — списание. Поступление без признаков оплаты за товары
и услуги от покупателя может быть займом, возвратом или «other».

Операции (id | дата | сумма | контрагент | КНП | назначение | текущая категория):
{tx_lines(part, m)}

Ответь только JSON-массивом без пояснений: [{{"id": 123, "category": "revenue"}}, ...]"""
    return [{"role": "user", "content": prompt}]


def parse_classification(text: str, part: list[dict]) -> dict[int, str]:
    ids = {t["id"] for t in part}
    result: dict[int, str] = {}
    for item in _json_array(text):
        try:
            tid, cat = int(item["id"]), str(item["category"])
        except (KeyError, TypeError, ValueError):
            continue
        if tid in ids and cat in CATEGORIES:
            result[tid] = cat
    return result


def classify(llm: LLM, txs: list[dict], batch: int = 60) -> dict[int, str]:
    """Категории для операций, отнесённых к выручке/поставщикам по умолчанию."""
    m = Masker(llm.mask)
    result: dict[int, str] = {}
    for i in range(0, len(txs), batch):
        part = txs[i:i + batch]
        text = llm.chat(classify_messages(part, m), effort="low", max_tokens=8000)
        result.update(parse_classification(text, part))
    return result


def _json_array(text: str) -> list:
    text = re.sub(r"```(?:json)?", "", text)
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        return []
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return []
    return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
