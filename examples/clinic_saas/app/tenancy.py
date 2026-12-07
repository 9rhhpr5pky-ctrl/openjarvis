"""Определение клиники (арендатора) по домену запроса.

Порядок: привязанный домен (tenants.domain) → поддомен вида
``<slug>.<base>`` → клиника по умолчанию из ``DEFAULT_TENANT``.
"""

from __future__ import annotations

import json
import os

from fastapi import HTTPException, Request


def load_tenant(db, host: str) -> dict | None:
    host = (host or "").split(":")[0].lower()
    t = db.one("SELECT * FROM tenants WHERE domain = ? AND active = 1", host) if host else None
    if not t and "." in host:
        t = db.one("SELECT * FROM tenants WHERE slug = ? AND active = 1", host.split(".")[0])
    if not t:
        t = db.one("SELECT * FROM tenants WHERE slug = ? AND active = 1",
                   os.environ.get("DEFAULT_TENANT", "marhatovna"))
    if t:
        t["settings"] = json.loads(t["settings"] or "{}")
    return t


def current_tenant(request: Request) -> dict:
    t = load_tenant(request.app.state.db, request.headers.get("host", ""))
    if not t:
        raise HTTPException(404, "Клиника не найдена")
    return t
