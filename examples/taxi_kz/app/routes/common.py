"""Общее для API: ошибки домена → HTTP-ответы."""

from __future__ import annotations

from fastapi import HTTPException

from ..orders import OrderError

ERR_STATUS = {"not_found": 404, "taken": 409, "driver_busy": 409, "has_active": 409,
              "bad_state": 409, "already_rated": 409, "not_available": 403}


def fail(code: str, message: str, status: int = 400):
    raise HTTPException(status, {"code": code, "message": message})


def order_error(e: OrderError):
    fail(e.code, str(e), ERR_STATUS.get(e.code, 400))
