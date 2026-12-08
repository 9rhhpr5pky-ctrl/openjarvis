"""Вход: пассажиры — по SMS-коду, водители и сотрудники — по паролю.

Пароли — scrypt, сессии — в БД (в cookie только случайный токен),
SMS-коды хранятся хешем и живут 5 минут, не больше 5 попыток.
"""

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
OTP_TTL_MIN = 5
OTP_MAX_ATTEMPTS = 5


def _now() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    try:
        _, salt, dk = (stored or "").split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
        return hmac.compare_digest(got.hex(), dk)
    except Exception:
        return False


def _hmac(value: str) -> str:
    key = os.environ.get("SECRET_KEY", "dev-secret").encode()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


# --- SMS-коды ---------------------------------------------------------------

def issue_otp(db, phone: str) -> str:
    code = f"{secrets.randbelow(10000):04d}"
    exp = (_now() + timedelta(minutes=OTP_TTL_MIN)).isoformat()
    db.run("INSERT INTO otp_codes(phone, code_hash, expires_at, attempts) VALUES (?,?,?,0) "
           "ON CONFLICT(phone) DO UPDATE SET code_hash = excluded.code_hash, "
           "expires_at = excluded.expires_at, attempts = 0",
           phone, _hmac(phone + ":" + code), exp)
    return code


def check_otp(db, phone: str, code: str) -> bool:
    row = db.one("SELECT * FROM otp_codes WHERE phone = ?", phone)
    if not row or row["expires_at"] < _now().isoformat() or row["attempts"] >= OTP_MAX_ATTEMPTS:
        return False
    if hmac.compare_digest(row["code_hash"], _hmac(phone + ":" + (code or "").strip())):
        db.run("DELETE FROM otp_codes WHERE phone = ?", phone)
        return True
    db.run("UPDATE otp_codes SET attempts = attempts + 1 WHERE phone = ?", phone)
    return False


# --- Сессии -----------------------------------------------------------------

def create_session(db, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    exp = (_now() + timedelta(days=SESSION_DAYS)).isoformat()
    db.run("INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?,?,?)",
           _hmac(token), user_id, exp)
    return token


def destroy_session(db, token: str | None) -> None:
    if token:
        db.run("DELETE FROM sessions WHERE token_hash = ?", _hmac(token))


def set_session_cookie(response, token: str) -> None:
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=os.environ.get("SECURE_COOKIES") == "1")


def current_user(request: Request) -> dict | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    db = request.app.state.db
    row = db.one("SELECT u.*, s.expires_at FROM sessions s JOIN users u ON u.id = s.user_id "
                 "WHERE s.token_hash = ? AND u.active = 1", _hmac(token))
    if not row:
        return None
    if row["expires_at"] < _now().isoformat():
        destroy_session(db, token)
        return None
    row.pop("password_hash", None)
    return row


def require_user(request: Request, roles: set[str] | None = None) -> dict:
    user = current_user(request)
    if not user:
        raise HTTPException(401, {"code": "auth", "message": "Требуется вход"})
    if roles and user["role"] not in roles:
        raise HTTPException(403, {"code": "forbidden", "message": "Недостаточно прав"})
    return user


def normalize_phone(raw: str) -> str | None:
    """Казахстанский мобильный номер → +7XXXXXXXXXX."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 11 and digits[0] in "78":
        digits = digits[1:]
    if len(digits) != 10 or digits[0] != "7":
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
            raise HTTPException(429, {"code": "rate_limited",
                                      "message": "Слишком много запросов, попробуйте позже"})
        q.append(now)


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")
