"""Отправка SMS. Подключите провайдера (Mobizon, SMSC.kz и т.п.) здесь.

Пока провайдер не настроен, держите ``DEMO_SMS=1``: код показывается на экране.
"""

from __future__ import annotations




def send_sms(phone: str, text: str) -> None:
    raise RuntimeError("SMS-провайдер не подключён: задайте DEMO_SMS=1 или реализуйте send_sms")
