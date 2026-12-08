"""API чата с AI-ассистентом."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .. import assistant
from ..auth import RateLimiter, client_ip
from ..plans import has_feature
from ..tenancy import current_tenant

router = APIRouter(prefix="/api/assistant")
chat_limiter = RateLimiter(limit=20, window=600)  # 20 сообщений за 10 минут с одного IP


class ChatIn(BaseModel):
    session: str | None = Field(None, max_length=100)
    message: str = Field(min_length=1, max_length=assistant.MAX_MESSAGE_CHARS)
    lang: str = "ru"


def _tenant(request: Request) -> dict:
    t = current_tenant(request)
    if not has_feature(t, "ai_assistant"):
        raise HTTPException(403, {"code": "plan", "message": "Ассистент недоступен на тарифе клиники"})
    return t


@router.get("/status")
def status(request: Request):
    t = current_tenant(request)
    return {"enabled": has_feature(t, "ai_assistant"),
            "mode": "ai" if request.app.state.ai_client is not None else "basic"}


@router.post("/chat")
def chat(request: Request, body: ChatIn):
    t = _tenant(request)
    chat_limiter.check(f"{t['id']}:{client_ip(request)}")
    return assistant.chat(request.app.state.db, t, body.session, body.message, body.lang,
                          client=request.app.state.ai_client)


@router.get("/history")
def history(request: Request, session: str = ""):
    return assistant.history(request.app.state.db, _tenant(request), session)
