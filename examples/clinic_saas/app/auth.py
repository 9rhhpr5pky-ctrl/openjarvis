"""Пароли (scrypt), сессии в БД, ограничение частоты запросов."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request

SESSION_COOKIE = "sid"
SESSION_DAYS = 30


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, dk = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
        return hmac.compare_digest(got.hex(), dk)
    except Exception:
        return False


def _token_hash(token: str) -> str:
    key = os.environ.get("SECRET_KEY", "dev-secret").encode()
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()


def create_session(db, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    exp = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).isoformat()
    db.run("INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?,?,?)",
           _token_hash(token), user_id, exp)
    return token


def destroy_session(db, token: str | None) -> None:
    if token:
        db.run("DELETE FROM sessions WHERE token_hash = ?", _token_hash(token))


def set_session_cookie(response, token: str) -> None:
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=os.environ.get("SECURE_COOKIES") == "1")


def current_user(request: Request, tenant: dict) -> dict | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    db = request.app.state.db
    row = db.one(
        "SELECT u.*, s.expires_at FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND u.active = 1", _token_hash(token))
    if not row or row["tenant_id"] != tenant["id"]:
        return None
    if row["expires_at"] < datetime.now(timezone.utc).isoformat():
        destroy_session(db, token)
        return None
    row.pop("password_hash", None)
    return row


def require_user(request: Request, tenant: dict, roles: set[str] | None = None) -> dict:
    user = current_user(request, tenant)
    if not user:
        raise HTTPException(401, "Требуется вход")
    if roles and user["role"] not in roles:
        raise HTTPException(403, "Недостаточно прав")
    return user


def normalize_phone(raw: str) -> str | None:
    """Казахстанский номер → +7XXXXXXXXXX."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 11 and digits[0] in "78":
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "67":
        return None
    return "+7" + digits


class RateLimiter:
    """Скользящее окно в памяти процесса: не больше ``limit`` событий за ``window`` секунд."""

    def __init__(self, limit: int, window: int):
        self.limit, self.window = limit, window
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            raise HTTPException(429, "Слишком много запросов, попробуйте позже")
        q.append(now)


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")
