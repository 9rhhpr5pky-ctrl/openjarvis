"""Видеоконсультации: к записи привязывается комната Jitsi Meet.

Jitsi бесплатный и работает в браузере телефона без установки приложения.
Адрес комнаты случайный — по нему нельзя угадать чужую консультацию.
Свой сервер Jitsi можно указать в ``VIDEO_BASE_URL``.
"""

from __future__ import annotations

import os
import secrets

from .db import add_column


def ensure_schema(db) -> None:
    add_column(db, "appointments", "video_room", "TEXT")


def base_url() -> str:
    return (os.environ.get("VIDEO_BASE_URL") or "https://meet.jit.si").rstrip("/")


def new_room(tenant: dict) -> str:
    return f"{tenant['slug']}-{secrets.token_hex(8)}"


def url(appt: dict) -> str | None:
    room = appt.get("video_room")
    return f"{base_url()}/{room}" if room else None


def set_video(db, tenant: dict, appt_id: int, on: bool) -> str | None:
    room = new_room(tenant) if on else None
    db.run("UPDATE appointments SET video_room = ? WHERE id = ? AND tenant_id = ?", room, appt_id, tenant["id"])
    return room and f"{base_url()}/{room}"
