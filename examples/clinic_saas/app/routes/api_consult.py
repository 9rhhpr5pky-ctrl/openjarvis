"""API фото-консультаций: клиент (сайт, кабинет) и клиника (панель)."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from .. import consult, summary
from ..auth import (RateLimiter, client_ip, create_session, current_user, hash_password,
                    normalize_phone, require_user, set_session_cookie)
from ..i18n import pick
from ..plans import has_feature
from ..tenancy import current_tenant

router = APIRouter(prefix="/api")
create_limiter = RateLimiter(limit=5, window=3600)
message_limiter = RateLimiter(limit=30, window=600)
check_limiter = RateLimiter(limit=60, window=600)
summary_limiter = RateLimiter(limit=30, window=600)

ERR_STATUS = {"too_many": 429, "closed": 409}


def _err(e: consult.ConsultError):
    raise HTTPException(ERR_STATUS.get(e.code, 400), {"code": e.code, "message": str(e)})


def _tenant(request: Request) -> dict:
    t = current_tenant(request)
    if not has_feature(t, "photo_consult"):
        raise HTTPException(403, {"code": "plan", "message": "Фото-консультации недоступны на тарифе клиники"})
    return t


def _not_found():
    raise HTTPException(404, {"code": "not_found", "message": "Консультация не найдена"})


def can_see(u: dict, c: dict) -> bool:
    if u["role"] == "admin":
        return True
    if u["role"] == "surgeon":
        return c["doctor_id"] in (None, u["doctor_id"])
    return c["client_id"] == u["id"]


def consultation_out(db, c: dict, lang: str, staff: bool = False) -> dict:
    out = {
        "id": c["id"], "status": c["status"], "created_at": c["created_at"], "updated_at": c["updated_at"],
        "service_id": c["service_id"], "service": pick(c, "service_name", lang) if c["service_id"] else "",
        "doctor_id": c["doctor_id"], "doctor": pick(c, "doctor_name", lang) if c["doctor_id"] else "",
        "photos": [{"id": p["id"], "width": p["width"], "height": p["height"], "angle": p["angle"],
                    "quality": [q for q in p["quality"].split(",") if q]}
                   for p in consult.photos(db, c["id"])],
        "messages": consult.messages(db, c["id"]),
    }
    if staff:
        out |= {"name": c["name"], "phone": c["phone"], "lang": c["lang"], "consent_at": c["consent_at"]}
    else:
        out["unread"] = bool(c["client_unread"])
    return out


# --- Клиент ---------------------------------------------------------------------

@router.post("/consultations")
async def create_consultation(
    request: Request, response: Response,
    description: str = Form(..., max_length=3000),
    consent: bool = Form(False),
    lang: str = Form("ru"),
    service_id: int | None = Form(None),
    doctor_id: int | None = Form(None),
    name: str = Form("", max_length=100),
    phone: str = Form("", max_length=30),
    password: str = Form("", max_length=128),
    angles: str = Form("", max_length=200),
    photos: list[UploadFile] = File(...),
):
    t = _tenant(request)
    db = request.app.state.db
    create_limiter.check(f"{t['id']}:{client_ip(request)}")
    if not consent:
        raise HTTPException(400, {"code": "consent", "message": "Нужно согласие на обработку данных и фото"})
    if len(photos) > consult.MAX_PHOTOS:
        _err(consult.ConsultError("too_many_photos", f"Не больше {consult.MAX_PHOTOS} фото"))
    data = []
    for f in photos:
        raw = await f.read(consult.MAX_UPLOAD + 1)
        if len(raw) > consult.MAX_UPLOAD:
            raise HTTPException(413, {"code": "too_big", "message": "Фото больше 15 МБ"})
        if raw:
            data.append(raw)

    user = current_user(request, t)
    new_user = None
    if user and user["role"] != "client":
        raise HTTPException(403, {"code": "staff", "message": "Сотрудники не могут отправлять консультации"})
    if not user:  # кабинет создаётся вместе с заявкой: ответ хирурга придёт туда
        p = normalize_phone(phone)
        if len(name.strip()) < 2:
            raise HTTPException(400, {"code": "bad_name", "message": "Укажите имя"})
        if not p:
            raise HTTPException(400, {"code": "bad_phone", "message": "Неверный номер телефона"})
        if len(password) < 6:
            raise HTTPException(400, {"code": "bad_password", "message": "Пароль — не короче 6 символов"})
        if db.one("SELECT 1 FROM users WHERE tenant_id = ? AND login = ?", t["id"], p):
            raise HTTPException(409, {"code": "exists", "message": "Номер уже зарегистрирован — войдите в кабинет"})
        uid = db.run("INSERT INTO users(tenant_id, role, login, name, password_hash, lang) VALUES (?, 'client', ?, ?, ?, ?)",
                     t["id"], p, name.strip(), hash_password(password), lang)
        user = new_user = db.one("SELECT * FROM users WHERE id = ?", uid)
    try:
        cid = consult.create(db, t, client=user, name=user["name"], phone=user["login"], description=description,
                             service_id=service_id, doctor_id=doctor_id, lang=lang, photos=data,
                             angles=angles.split(","))
    except consult.ConsultError as e:
        if new_user:  # заявка не создалась — не оставляем пустой кабинет
            db.run("DELETE FROM users WHERE id = ?", new_user["id"])
        _err(e)
    if new_user:
        set_session_cookie(response, create_session(db, new_user["id"]))
    return {"id": cid}


@router.get("/me/consultations")
def my_consultations(request: Request, lang: str = "ru"):
    t = _tenant(request)
    u = require_user(request, t, {"client"})
    db = request.app.state.db
    rows = db.all("SELECT id FROM consultations WHERE tenant_id = ? AND client_id = ? ORDER BY updated_at DESC, id DESC",
                  t["id"], u["id"])
    return [consultation_out(db, consult.get(db, t, r["id"]), lang) for r in rows]


@router.post("/me/consultations/{cid}/read")
def mark_read(request: Request, cid: int):
    t = _tenant(request)
    u = require_user(request, t, {"client"})
    request.app.state.db.run("UPDATE consultations SET client_unread = 0 WHERE id = ? AND tenant_id = ? AND client_id = ?",
                             cid, t["id"], u["id"])
    return {"ok": True}


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=3000)


@router.post("/me/consultations/{cid}/messages")
def client_message(request: Request, cid: int, body: MessageIn):
    t = _tenant(request)
    u = require_user(request, t, {"client"})
    db = request.app.state.db
    message_limiter.check(f"{t['id']}:{u['id']}")
    c = consult.get(db, t, cid)
    if not c or c["client_id"] != u["id"]:
        _not_found()
    try:
        consult.add_message(db, c, author="client", user=u, text=body.text)
    except consult.ConsultError as e:
        _err(e)
    return {"ok": True}


@router.get("/consult-photos/{pid}")
def photo(request: Request, pid: int, thumb: bool = False):
    """Фото отдаются только владельцу и сотрудникам клиники, без кэширования."""
    t = _tenant(request)
    u = require_user(request, t)
    db = request.app.state.db
    p = db.one("SELECT * FROM consult_photos WHERE id = ? AND tenant_id = ?", pid, t["id"])
    c = consult.get(db, t, p["consultation_id"]) if p else None
    if not c or not can_see(u, c):
        _not_found()
    try:
        data = consult.read_photo(t, p, thumb)
    except Exception:
        raise HTTPException(410, {"code": "gone", "message": "Файл недоступен"})
    return Response(data, media_type="image/jpeg", headers={
        "Cache-Control": "private, no-store", "Content-Disposition": f'inline; filename="photo-{pid}.jpg"',
        "X-Robots-Tag": "noindex"})


# --- Панель клиники -----------------------------------------------------------------

def _staff(request: Request, admin_only: bool = False) -> tuple[dict, dict]:
    t = _tenant(request)
    return t, require_user(request, t, {"admin"} if admin_only else {"admin", "surgeon"})


def _staff_get(db, t: dict, u: dict, cid: int) -> dict:
    c = consult.get(db, t, cid)
    if not c or not can_see(u, c):
        _not_found()
    return c


@router.get("/admin/consultations")
def staff_list(request: Request, status: str = "", lang: str = "ru"):
    t, u = _staff(request)
    db = request.app.state.db
    where, args = ["c.tenant_id = ?"], [t["id"]]
    if u["role"] == "surgeon":
        where.append("(c.doctor_id IS NULL OR c.doctor_id = ?)")
        args.append(u["doctor_id"])
    if status in ("new", "answered", "closed"):
        where.append("c.status = ?")
        args.append(status)
    rows = db.all(
        "SELECT c.*, d.name_ru AS doctor_name_ru, d.name_kk AS doctor_name_kk, s.name_ru AS service_name_ru, "
        "s.name_kk AS service_name_kk, (SELECT COUNT(*) FROM consult_photos p WHERE p.consultation_id = c.id) AS n_photos, "
        "(SELECT id FROM consult_photos p WHERE p.consultation_id = c.id ORDER BY id LIMIT 1) AS cover, "
        "(SELECT text FROM consult_messages m WHERE m.consultation_id = c.id ORDER BY id LIMIT 1) AS first_text "
        "FROM consultations c LEFT JOIN doctors d ON d.id = c.doctor_id LEFT JOIN services s ON s.id = c.service_id "
        f"WHERE {' AND '.join(where)} ORDER BY CASE c.status WHEN 'new' THEN 0 WHEN 'answered' THEN 1 ELSE 2 END, "
        "c.updated_at DESC LIMIT 200", *args)
    return [{"id": r["id"], "status": r["status"], "name": r["name"], "phone": r["phone"],
             "service": pick(r, "service_name", lang) if r["service_id"] else "",
             "doctor": pick(r, "doctor_name", lang) if r["doctor_id"] else "", "doctor_id": r["doctor_id"],
             "photos": r["n_photos"], "cover": r["cover"], "preview": (r["first_text"] or "")[:160],
             "created_at": r["created_at"], "updated_at": r["updated_at"]} for r in rows]


@router.get("/admin/consultations/{cid}")
def staff_detail(request: Request, cid: int, lang: str = "ru"):
    t, u = _staff(request)
    db = request.app.state.db
    c = _staff_get(db, t, u, cid)
    consult.audit(db, t, cid, u, "view")
    out = consultation_out(db, c, lang, staff=True)
    out["log"] = db.all("SELECT user_name, action, at FROM consult_audit WHERE consultation_id = ? AND tenant_id = ? "
                        "ORDER BY id DESC LIMIT 30", cid, t["id"])
    return out


@router.get("/admin/consultations/{cid}/summary")
def staff_summary(request: Request, cid: int):
    t, u = _staff(request)
    db = request.app.state.db
    c = _staff_get(db, t, u, cid)
    summary_limiter.check(f"{t['id']}:{u['id']}")
    return summary.make(db, t, c, request.app.state.ai_client)


@router.post("/photo-check")
async def photo_check(request: Request, photo: UploadFile = File(...)):
    """Проверка фото до отправки: пациент сразу видит, если снимок тёмный или смазан."""
    t = _tenant(request)
    check_limiter.check(f"{t['id']}:{client_ip(request)}")
    raw = await photo.read(consult.MAX_UPLOAD + 1)
    if len(raw) > consult.MAX_UPLOAD:
        raise HTTPException(413, {"code": "too_big", "message": "Файл слишком большой"})
    try:
        full, *_ = consult.process_image(raw)
    except consult.ConsultError as e:
        _err(e)
    return {"issues": consult.quality(full)}


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    close: bool = False


@router.post("/admin/consultations/{cid}/reply")
def staff_reply(request: Request, cid: int, body: ReplyIn):
    t, u = _staff(request)
    db = request.app.state.db
    c = _staff_get(db, t, u, cid)
    try:
        consult.add_message(db, c, author="staff", user=u, text=body.text)
    except consult.ConsultError as e:
        _err(e)
    if body.close:
        db.run("UPDATE consultations SET status = 'closed' WHERE id = ?", cid)
    if u["role"] == "surgeon" and c["doctor_id"] is None:  # кто ответил, тот и ведёт
        db.run("UPDATE consultations SET doctor_id = ? WHERE id = ?", u["doctor_id"], cid)
    consult.audit(db, t, cid, u, "reply")
    return {"ok": True}


class StatusIn(BaseModel):
    status: str = Field(pattern=r"^(new|answered|closed)$")


@router.post("/admin/consultations/{cid}/status")
def staff_status(request: Request, cid: int, body: StatusIn):
    t, u = _staff(request)
    db = request.app.state.db
    _staff_get(db, t, u, cid)
    db.run("UPDATE consultations SET status = ?, updated_at = datetime('now') WHERE id = ?", body.status, cid)
    consult.audit(db, t, cid, u, "status")
    return {"ok": True}


class AssignIn(BaseModel):
    doctor_id: int | None = None


@router.post("/admin/consultations/{cid}/assign")
def staff_assign(request: Request, cid: int, body: AssignIn):
    t, u = _staff(request, admin_only=True)
    db = request.app.state.db
    _staff_get(db, t, u, cid)
    if body.doctor_id and not db.one("SELECT 1 FROM doctors WHERE id = ? AND tenant_id = ?", body.doctor_id, t["id"]):
        raise HTTPException(404, {"code": "not_found", "message": "Врач не найден"})
    db.run("UPDATE consultations SET doctor_id = ? WHERE id = ?", body.doctor_id, cid)
    consult.audit(db, t, cid, u, "assign")
    return {"ok": True}


@router.delete("/admin/consultations/{cid}")
def staff_delete(request: Request, cid: int):
    """Удаляет заявку вместе с фото (например, по просьбе клиента)."""
    t, u = _staff(request, admin_only=True)
    db = request.app.state.db
    _staff_get(db, t, u, cid)
    consult.remove(db, t, cid)
    consult.audit(db, t, cid, u, "delete")
    return {"ok": True}
