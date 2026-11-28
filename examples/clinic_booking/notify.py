"""Уведомления: Telegram для персонала клиники и SMS-напоминания пациентам.

Всё настраивается переменными окружения; если ничего не задано,
уведомления просто пишутся в консоль сервера.

    TELEGRAM_BOT_TOKEN   токен бота от @BotFather
    TELEGRAM_CHAT_ID     id чата/группы персонала, куда слать сообщения
    SMS_WEBHOOK_URL      адрес, куда POST-ом уходит {"phone": "...", "text": "..."}
                         (свой шлюз или адаптер к SMS-провайдеру)
    SMS_WEBHOOK_TOKEN    необязательный токен: заголовок Authorization: Bearer ...
"""

from __future__ import annotations

import json
import os
import queue
import threading
import time
import urllib.request
from datetime import datetime, timedelta

from clinic import Clinic

MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря"]
WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]


def human_date(iso: str) -> str:
    d = datetime.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} ({WEEKDAYS[d.weekday()]})"


def _post_json(url: str, payload: dict, headers: dict | None = None) -> None:
    req = urllib.request.Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=15) as r:
        r.read()


class Notifier:
    """Отправка в фоне: запись пациента никогда не ждёт Telegram или SMS."""

    def __init__(self, env=os.environ, sender=_post_json):
        self.tg_token = env.get("TELEGRAM_BOT_TOKEN", "")
        self.tg_chat = env.get("TELEGRAM_CHAT_ID", "")
        self.sms_url = env.get("SMS_WEBHOOK_URL", "")
        self.sms_token = env.get("SMS_WEBHOOK_TOKEN", "")
        self._send = sender
        self._q: queue.Queue = queue.Queue()
        threading.Thread(target=self._worker, daemon=True).start()

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.tg_token and self.tg_chat)

    @property
    def sms_enabled(self) -> bool:
        return bool(self.sms_url)

    def status(self) -> dict:
        return {"telegram": self.telegram_enabled, "sms": self.sms_enabled}

    def staff(self, text: str) -> None:
        if not self.telegram_enabled:
            print("[уведомление персоналу]", text.replace("\n", " | "))
            return
        url = f"https://api.telegram.org/bot{self.tg_token}/sendMessage"
        self._q.put((url, {"chat_id": self.tg_chat, "text": text}, {}))

    def sms(self, phone: str, text: str) -> bool:
        if not self.sms_enabled:
            print(f"[SMS {phone}]", text)
            return False
        headers = {"Authorization": f"Bearer {self.sms_token}"} if self.sms_token else {}
        self._q.put((self.sms_url, {"phone": phone, "text": text}, headers))
        return True

    def _worker(self) -> None:
        while True:
            url, payload, headers = self._q.get()
            for attempt in range(3):
                try:
                    self._send(url, payload, headers)
                    break
                except Exception as e:  # noqa: BLE001
                    host = url.split("/")[2] if "//" in url else url
                    print(f"Не удалось отправить уведомление на {host}: {e!r}")
                    time.sleep(2 ** attempt)

    # ---------------------------------------------------- события клиники
    def on_event(self, event: str, a: dict) -> None:
        when = f"{human_date(a['date'])}, {a['time']}"
        who = f"{a['patient_name']}, {a['phone']}"
        doc = f"{a['specialty']} {a['doctor_name']}"
        text = {
            "booked": f"🟢 Новая запись № {a['id']}"
                      f"{' (онлайн)' if a.get('source') == 'online' else ''}\n"
                      f"{when}\n{doc}\n{who}"
                      + (f"\nКомментарий: {a['comment']}" if a.get("comment") else ""),
            "cancelled_by_patient": f"🔴 Пациент отменил запись № {a['id']}\n{when}\n{doc}\n{who}",
            "cancelled_by_admin": f"⚪ Запись № {a['id']} отменена администратором\n{when}\n{doc}\n{who}",
            "rescheduled": f"🔁 Запись № {a['id']} перенесена\n"
                           f"было: {human_date(a['old_date'])}, {a['old_time']}\n"
                           f"стало: {when}\n{doc}\n{who}",
        }.get(event)
        if text:
            self.staff(text)


def reminder_text(clinic_settings: dict, a: dict) -> str:
    name = clinic_settings["clinic_name"]
    addr = clinic_settings.get("clinic_address") or ""
    phone = clinic_settings.get("clinic_phone") or ""
    text = (f"{name}: напоминаем о приёме {human_date(a['date'])} в {a['time']}, "
            f"{a['specialty'].lower()} {a['doctor_name']}.")
    if addr:
        text += f" Адрес: {addr}."
    if phone:
        text += f" Перенести или отменить: {phone}."
    return text


def digest_text(clinic: Clinic, day: str) -> str:
    rows = [a for a in clinic.list_appointments(day) if a["status"] == "booked"]
    if not rows:
        return f"📋 На {human_date(day)} записей нет."
    lines = [f"📋 Записи на {human_date(day)} — {len(rows)}:"]
    for a in rows:
        lines.append(f"{a['time']} · {a['doctor_name']} · {a['patient_name']}, {a['phone']}")
    return "\n".join(lines)


class Scheduler:
    """Фоновые задачи раз в минуту: напоминания пациентам и сводка на завтра."""

    def __init__(self, clinic: Clinic, notifier: Notifier, now=datetime.now):
        self.clinic, self.notifier, self._now = clinic, notifier, now

    def tick(self) -> None:
        cfg = self.clinic.settings()
        if self.notifier.sms_enabled:
            for a in self.clinic.due_reminders():
                self.notifier.sms(a["phone"], reminder_text(cfg, a))
                self.clinic.mark_reminded(a["id"])
        now = self._now()
        today = now.date().isoformat()
        if now.hour >= cfg["digest_hour"] and self.clinic.get_internal("last_digest") != today:
            tomorrow = (now.date() + timedelta(days=1)).isoformat()
            self.notifier.staff(digest_text(self.clinic, tomorrow))
            self.clinic.set_internal("last_digest", today)

    def start(self) -> None:
        def loop():
            while True:
                try:
                    self.tick()
                except Exception as e:  # noqa: BLE001
                    print("Ошибка планировщика:", repr(e))
                time.sleep(60)
        threading.Thread(target=loop, daemon=True).start()
