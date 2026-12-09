"""Отчёты владельцу и настройка Telegram."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from .. import notify, reports
from .api_admin import staff

router = APIRouter(prefix="/api/admin")


@router.get("/reports")
def get_reports(request: Request, days: int = 30):
    t, _ = staff(request, admin_only=True)
    return reports.build(request.app.state.db, t, max(1, min(365, days)))


def _need_telegram(t: dict):
    if not notify.bot_token():
        raise HTTPException(400, {"code": "no_token", "message": "На сервере не задан TELEGRAM_BOT_TOKEN"})
    if not notify.chat_id(t):
        raise HTTPException(400, {"code": "no_chat", "message": "Укажите ID чата в настройках и сохраните"})


@router.post("/telegram/test")
def telegram_test(request: Request):
    t, u = staff(request, admin_only=True)
    _need_telegram(t)
    if not notify.send(t, f"✅ Уведомления клиники подключены ({u['name']}).", wait=True):
        raise HTTPException(502, {"code": "telegram", "message": "Telegram не принял сообщение: проверьте токен, ID чата "
                                                               "и что бот добавлен в чат"})
    return {"ok": True}


@router.post("/reports/send")
def report_send(request: Request):
    t, _ = staff(request, admin_only=True)
    _need_telegram(t)
    if not reports.send_weekly(request.app.state.db, t, wait=True):
        raise HTTPException(502, {"code": "telegram", "message": "Telegram не принял сообщение"})
    return {"ok": True}
