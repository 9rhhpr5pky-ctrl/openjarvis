"""API послеоперационного сопровождения: пациент (кабинет) и клиника (панель)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from .. import consult, recovery
from ..auth import RateLimiter, normalize_phone, require_user
from ..i18n import pick
from ..plans import has_feature
from ..tenancy import current_tenant

router = APIRouter(prefix="/api")
checkin_limiter = RateLimiter(limit=10, window=3600)

ERR_STATUS = {"exists": 409, "too_many": 429, "finished": 409, "no_client": 404}


def _err(e: consult.ConsultError):
    raise HTTPException(ERR_STATUS.get(e.code, 400), {"code": e.code, "message": str(e)})


def _tenant(request: Request) -> dict:
    t = current_tenant(request)
    if not has_feature(t, "recovery"):
        raise HTTPException(403, {"code": "plan", "message": "Сопровождение недоступно на тарифе клиники"})
    return t


def _not_found():
    raise HTTPException(404, {"code": "not_found", "message": "Сопровождение не найдено"})


def can_see(u: dict, r: dict) -> bool:
    if u["role"] == "admin":
        return True
    if u["role"] == "surgeon":
        return r["doctor_id"] == u["doctor_id"]
    return r["client_id"] == u["id"]


def checkin_out(c: dict, lang: str) -> dict:
    i = 1 if lang == "kk" else 0
    return {"id": c["id"], "day": c["day"], "pain": c["pain"], "swelling": c["swelling"],
            "temperature": c["temperature"], "flags": c["flags"],
            "flag_labels": [recovery.FLAGS[f][i] for f in c["flags"] if f in recovery.FLAGS],
            "note": c["note"], "alert": bool(c["alert"]), "photos": c["photos"], "photo_items": c["photo_items"],
            "reply": c["staff_reply"], "reply_by": c["staff_name"], "replied_at": c["replied_at"],
            "created_at": c["created_at"]}


def recovery_out(db, t: dict, r: dict, lang: str, staff: bool = False) -> dict:
    today = recovery.today(t)
    items = recovery.checkins(db, r["id"])
    out = {
        "id": r["id"], "status": r["status"], "surgery_date": r["surgery_date"],
        "day_n": (today - date.fromisoformat(r["surgery_date"])).days,
        "doctor_id": r["doctor_id"], "doctor": pick(r, "doctor_name", lang) if r["doctor_id"] else "",
        "service_id": r["service_id"], "service": pick(r, "service_name", lang) if r["service_id"] else "",
        "instructions": r["instructions"],
        "today_count": sum(1 for c in items if c["day"] == today.isoformat()),
        "checkins": [checkin_out(c, lang) for c in items],
        "milestones": [{"id": m["id"], "title": pick(m, "title", lang), "due_date": m["due_date"],
                        "done": bool(m["done"]), "overdue": not m["done"] and m["due_date"] < today.isoformat()}
                       for m in recovery.milestones(db, r["id"])],
    }
    done = recovery.ratings(db, r["id"])
    out["ratings"] = done
    out["rating_due"] = recovery.rating_due(r, done, today)
    if staff:
        out |= {"client_name": r["client_name"], "client_phone": r["client_phone"]}
    else:
        out["unread"] = any(c["client_unread"] for c in items)
        out["clinic_phone"] = t["settings"].get("phone", "")
    return out


# --- Пациент -------------------------------------------------------------------

@router.get("/recovery/flags")
def flags(lang: str = "ru"):
    i = 1 if lang == "kk" else 0
    return [{"code": k, "label": v[i], "emergency": k in recovery.EMERGENCY} for k, v in recovery.FLAGS.items()]


@router.get("/me/recoveries")
def my_recoveries(request: Request, lang: str = "ru"):
    t = _tenant(request)
    u = require_user(request, t, {"client"})
    db = request.app.state.db
    rows = db.all("SELECT id FROM recoveries WHERE tenant_id = ? AND client_id = ? ORDER BY status = 'finished', id DESC",
                  t["id"], u["id"])
    return [recovery_out(db, t, recovery.get(db, t, r["id"]), lang) for r in rows]


@router.post("/me/recoveries/{rid}/checkins")
async def my_checkin(
    request: Request, rid: int,
    pain: int = Form(...), swelling: int = Form(...), temperature: str = Form(""),
    flags: str = Form(""), note: str = Form("", max_length=2000), angles: str = Form("", max_length=100),
    photos: list[UploadFile] = File(default=[]),
):
    t = _tenant(request)
    u = require_user(request, t, {"client"})
    db = request.app.state.db
    checkin_limiter.check(f"{t['id']}:{u['id']}")
    r = recovery.get(db, t, rid)
    if not r or r["client_id"] != u["id"]:
        _not_found()
    try:
        temp = float(temperature.replace(",", ".")) if temperature.strip() else None
    except ValueError:
        raise HTTPException(400, {"code": "bad_temp", "message": "Проверьте температуру"})
    data = []
    for f in photos[:recovery.MAX_PHOTOS_PER_CHECKIN + 1]:
        raw = await f.read(consult.MAX_UPLOAD + 1)
        if len(raw) > consult.MAX_UPLOAD:
            raise HTTPException(413, {"code": "too_big", "message": "Фото больше 15 МБ"})
        if raw:
            data.append(raw)
    try:
        res = recovery.add_checkin(db, t, r, pain=pain, swelling=swelling, temperature=temp,
                                   flags=[x for x in flags.split(",") if x], note=note, photos=data,
                                   angles=angles.split(","))
    except consult.ConsultError as e:
        _err(e)
    return res | {"clinic_phone": t["settings"].get("phone", "")}


class RatingIn(BaseModel):
    month: int
    score: int = Field(ge=1, le=10)
    comment: str = Field("", max_length=2000)


@router.post("/me/recoveries/{rid}/rating")
def my_rating(request: Request, rid: int, body: RatingIn):
    t = _tenant(request)
    u = require_user(request, t, {"client"})
    db = request.app.state.db
    r = recovery.get(db, t, rid)
    if not r or r["client_id"] != u["id"]:
        _not_found()
    try:
        recovery.rate(db, r, t, body.month, body.score, body.comment)
    except consult.ConsultError as e:
        _err(e)
    return {"ok": True}


@router.post("/me/recoveries/{rid}/read")
def my_read(request: Request, rid: int):
    t = _tenant(request)
    u = require_user(request, t, {"client"})
    db = request.app.state.db
    r = recovery.get(db, t, rid)
    if r and r["client_id"] == u["id"]:
        db.run("UPDATE recovery_checkins SET client_unread = 0 WHERE recovery_id = ?", rid)
    return {"ok": True}


@router.get("/recovery-photos/{pid}")
def photo(request: Request, pid: int, thumb: bool = False):
    t = _tenant(request)
    u = require_user(request, t)
    db = request.app.state.db
    p = db.one("SELECT * FROM recovery_photos WHERE id = ? AND tenant_id = ?", pid, t["id"])
    r = recovery.get(db, t, p["recovery_id"]) if p else None
    if not r or not can_see(u, r):
        _not_found()
    try:
        data = consult.read_photo(t, p, thumb)
    except Exception:
        raise HTTPException(410, {"code": "gone", "message": "Файл недоступен"})
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store", "X-Robots-Tag": "noindex"})


# --- Панель клиники -------------------------------------------------------------

def _staff(request: Request, admin_only: bool = False) -> tuple[dict, dict]:
    t = _tenant(request)
    return t, require_user(request, t, {"admin"} if admin_only else {"admin", "surgeon"})


def _staff_get(db, t, u, rid) -> dict:
    r = recovery.get(db, t, rid)
    if not r or not can_see(u, r):
        _not_found()
    return r


@router.get("/admin/recoveries")
def staff_list(request: Request, status: str = "active", lang: str = "ru"):
    t, u = _staff(request)
    db = request.app.state.db
    where, args = ["r.tenant_id = ?", "r.status = ?"], [t["id"], "finished" if status == "finished" else "active"]
    if u["role"] == "surgeon":
        where.append("r.doctor_id = ?")
        args.append(u["doctor_id"])
    today = recovery.today(t)
    rows = db.all(
        "SELECT r.*, u.name AS client_name, u.login AS client_phone, d.name_ru AS doctor_name_ru, d.name_kk AS doctor_name_kk, "
        "s.name_ru AS service_name_ru, s.name_kk AS service_name_kk, "
        "(SELECT COUNT(*) FROM recovery_checkins c WHERE c.recovery_id = r.id AND c.alert = 1 AND c.alert_seen = 0) AS alerts, "
        "(SELECT MAX(day) FROM recovery_checkins c WHERE c.recovery_id = r.id) AS last_day, "
        "(SELECT pain FROM recovery_checkins c WHERE c.recovery_id = r.id ORDER BY id DESC LIMIT 1) AS last_pain, "
        "(SELECT MIN(due_date) FROM recovery_milestones m WHERE m.recovery_id = r.id AND m.done = 0) AS next_due "
        f"FROM recoveries r JOIN users u ON u.id = r.client_id LEFT JOIN doctors d ON d.id = r.doctor_id "
        f"LEFT JOIN services s ON s.id = r.service_id WHERE {' AND '.join(where)} "
        "ORDER BY alerts DESC, r.surgery_date DESC", *args)
    return [{"id": r["id"], "client_name": r["client_name"], "client_phone": r["client_phone"],
             "doctor": pick(r, "doctor_name", lang) if r["doctor_id"] else "",
             "service": pick(r, "service_name", lang) if r["service_id"] else "",
             "surgery_date": r["surgery_date"], "day_n": (today - date.fromisoformat(r["surgery_date"])).days,
             "alerts": r["alerts"], "last_day": r["last_day"], "last_pain": r["last_pain"],
             "no_checkin_today": r["last_day"] != today.isoformat(), "next_due": r["next_due"]} for r in rows]


class RecoveryIn(BaseModel):
    phone: str = Field(max_length=30)
    doctor_id: int | None = None
    service_id: int | None = None
    surgery_date: str
    instructions: str = Field("", max_length=5000)


@router.post("/admin/recoveries")
def staff_create(request: Request, body: RecoveryIn):
    t, u = _staff(request)
    db = request.app.state.db
    phone = normalize_phone(body.phone)
    client = phone and db.one("SELECT * FROM users WHERE tenant_id = ? AND login = ? AND role = 'client'", t["id"], phone)
    if not client:
        raise HTTPException(404, {"code": "no_client", "message":
                                  "У пациента нет личного кабинета с этим номером — попросите зарегистрироваться на сайте"})
    doctor_id = u["doctor_id"] if u["role"] == "surgeon" else body.doctor_id
    if doctor_id and not db.one("SELECT 1 FROM doctors WHERE id = ? AND tenant_id = ?", doctor_id, t["id"]):
        raise HTTPException(404, {"code": "not_found", "message": "Врач не найден"})
    service_id = body.service_id if body.service_id and db.one(
        "SELECT 1 FROM services WHERE id = ? AND tenant_id = ?", body.service_id, t["id"]) else None
    try:
        rid = recovery.create(db, t, client_id=client["id"], doctor_id=doctor_id, service_id=service_id,
                              surgery_date=body.surgery_date, instructions=body.instructions, created_by=u["id"])
    except consult.ConsultError as e:
        _err(e)
    return {"id": rid}


@router.get("/admin/recoveries/{rid}")
def staff_detail(request: Request, rid: int, lang: str = "ru"):
    t, u = _staff(request)
    db = request.app.state.db
    r = _staff_get(db, t, u, rid)
    out = recovery_out(db, t, r, lang, staff=True)
    db.run("UPDATE recovery_checkins SET alert_seen = 1 WHERE recovery_id = ? AND alert = 1", rid)
    return out


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=3000)


@router.post("/admin/recoveries/{rid}/checkins/{cid}/reply")
def staff_reply(request: Request, rid: int, cid: int, body: ReplyIn):
    t, u = _staff(request)
    db = request.app.state.db
    _staff_get(db, t, u, rid)
    try:
        recovery.reply(db, cid, rid, u, body.text)
    except consult.ConsultError as e:
        _err(e)
    return {"ok": True}


class InstructionsIn(BaseModel):
    instructions: str = Field("", max_length=5000)


@router.post("/admin/recoveries/{rid}/instructions")
def staff_instructions(request: Request, rid: int, body: InstructionsIn):
    t, u = _staff(request)
    db = request.app.state.db
    _staff_get(db, t, u, rid)
    db.run("UPDATE recoveries SET instructions = ? WHERE id = ?", body.instructions.strip(), rid)
    return {"ok": True}


class MilestoneIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    due_date: str


@router.post("/admin/recoveries/{rid}/milestones")
def staff_add_milestone(request: Request, rid: int, body: MilestoneIn):
    t, u = _staff(request)
    db = request.app.state.db
    _staff_get(db, t, u, rid)
    try:
        date.fromisoformat(body.due_date)
    except ValueError:
        raise HTTPException(400, {"code": "bad_date", "message": "Неверная дата"})
    db.run("INSERT INTO recovery_milestones(recovery_id, title_ru, title_kk, due_date) VALUES (?,?,?,?)",
           rid, body.title.strip(), body.title.strip(), body.due_date)
    return {"ok": True}


class DoneIn(BaseModel):
    done: bool


@router.post("/admin/recoveries/{rid}/milestones/{mid}")
def staff_milestone_done(request: Request, rid: int, mid: int, body: DoneIn):
    t, u = _staff(request)
    db = request.app.state.db
    _staff_get(db, t, u, rid)
    db.run("UPDATE recovery_milestones SET done = ? WHERE id = ? AND recovery_id = ?", int(body.done), mid, rid)
    return {"ok": True}


class StatusIn(BaseModel):
    status: str = Field(pattern=r"^(active|finished)$")


@router.post("/admin/recoveries/{rid}/status")
def staff_status(request: Request, rid: int, body: StatusIn):
    t, u = _staff(request)
    db = request.app.state.db
    r = _staff_get(db, t, u, rid)
    if body.status == "active" and db.one("SELECT 1 FROM recoveries WHERE tenant_id = ? AND client_id = ? "
                                          "AND status = 'active' AND id != ?", t["id"], r["client_id"], rid):
        raise HTTPException(409, {"code": "exists", "message": "У пациента уже есть активное сопровождение"})
    db.run("UPDATE recoveries SET status = ? WHERE id = ?", body.status, rid)
    return {"ok": True}


@router.delete("/admin/recoveries/{rid}")
def staff_delete(request: Request, rid: int):
    t, u = _staff(request, admin_only=True)
    db = request.app.state.db
    _staff_get(db, t, u, rid)
    recovery.remove(db, t, rid)
    return {"ok": True}
