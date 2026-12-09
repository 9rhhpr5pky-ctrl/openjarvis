"""Уведомления клинике в Telegram.

Нужны две вещи: токен бота в переменной окружения ``TELEGRAM_BOT_TOKEN``
(бот создаётся у @BotFather) и ID чата клиники в настройках панели
(``telegram_chat_id``). Без них уведомления просто не отправляются.
Отправка идёт в фоне и никогда не ломает запрос пациента.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import urllib.request

log = logging.getLogger("clinic.notify")

# Тесты подменяют эту функцию, чтобы ничего не уходило в сеть.
_sent: list[tuple[str, str]] = []


def bot_token() -> str:
    return os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()


def chat_id(tenant: dict) -> str:
    return str((tenant.get("settings") or {}).get("telegram_chat_id") or "").strip()


def enabled(tenant: dict) -> bool:
    return bool(bot_token() and chat_id(tenant))


def _post(token: str, chat: str, text: str) -> bool:
    data = json.dumps({"chat_id": chat, "text": text[:4000], "disable_web_page_preview": True}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200
    except Exception as e:  # сеть, неверный токен, бот не добавлен в чат
        log.warning("TELEGRAM ERROR: %s", e)
        return False


def send(tenant: dict, text: str, *, wait: bool = False) -> bool:
    """Отправить сообщение в чат клиники. wait=True — дождаться ответа (кнопка «проверить»)."""
    if not enabled(tenant):
        return False
    token, chat = bot_token(), chat_id(tenant)
    _sent.append((chat, text))
    if wait:
        return _post(token, chat, text)
    threading.Thread(target=_post, args=(token, chat, text), daemon=True).start()
    return True
