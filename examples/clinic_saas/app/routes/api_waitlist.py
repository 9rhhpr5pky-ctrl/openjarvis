"""API листа ожидания и видеоконсультаций."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .. import booking, video, waitlist
from ..auth import require_user
from ..tenancy import current_tenant
from .api_admin import appt_out, check_appt_access, staff
from ..i18n import pick

router = APIRouter(prefix="/api")


def _err(e: booking.BookingError):
    raise HTTPException(400, {"code": e.code, "message": str(e)})


def _entry_out(db, t: dict, w: dict, lang: str) -> dict:
    return {"id": w["id"], "doctor_id": w["doctor_id"], "service_id": w["service_id"], "date_from": w["date_from"],
            "date_to": w["date_to"], "note": w["note"], "status": w["status"], "created_at": w["created_at"],
            "doctor": w.get("doctor_name_ru") and pick(w, "doctor_name", lang),
            "service": w.get("service_name_ru") and pick(w, "service_name", lang),
            "offers": [{"id": o["id"], "date": o["date"], "time": o["time"], "doctor_id": o["doctor_id"],
                        "doctor": (o["doctor_kk"] if lang == "kk" and o["doctor_kk"] else o["doctor_ru"])}
                       for o in (waitlist.offers(db, t, w["id"]) if w["status"] == "active" else [])]}


_SELECT = ("SELECT w.*, d.name_ru AS doctor_name_ru, d.name_kk AS doctor_name_kk, s.name_ru AS service_name_ru, "
           "s.name_kk AS service_name_kk, u.name AS client_name, u.login AS client_phone FROM waitlist w "
           "JOIN users u ON u.id = w.client_id LEFT JOIN doctors d ON d.id = w.doctor_id "
           "LEFT JOIN services s ON s.id = w.service_id ")


# --- Пациент ------------------------------------------------------------------

class WaitIn(BaseModel):
    doctor_id: int | None = None
    service_id: int | None = None
    date_from: str
    date_to: str
    note: str = Field("", max_length=500)


@router.get("/me/waitlist")
def my_waitlist(request: Request, lang: str = "ru"):
    t = current_tenant(request)
    u = require_user(request, t, {"client"})
    db = request.app.state.db
    waitlist.expire_old(db, t)
    rows = db.all(_SELECT + "WHERE w.tenant_id = ? AND w.client_id = ? AND w.status = 'active' ORDER BY w.id DESC",
                  t["id"], u["id"])
    return [_entry_out(db, t, w, lang) for w in rows]


@router.post("/me/waitlist")
def my_waitlist_add(request: Request, body: WaitIn):
    t = current_tenant(request)
    u = require_user(request, t, {"client"})
    try:
        return {"id": waitlist.add(request.app.state.db, t, client_id=u["id"], doctor_id=body.doctor_id,
                                   service_id=body.service_id, date_from=body.date_from, date_to=body.date_to,
                                   note=body.note)}
    except booking.BookingError as e:
        _err(e)


@router.delete("/me/waitlist/{wid}")
def my_waitlist_cancel(request: Request, wid: int):
    t = current_tenant(request)
    u = require_user(request, t, {"client"})
    request.app.state.db.run("UPDATE waitlist SET status = 'cancelled' WHERE id = ? AND tenant_id = ? AND client_id = ? "
                             "AND status = 'active'", wid, t["id"], u["id"])
    return {"ok": True}


class AcceptIn(BaseModel):
    lang: str = "ru"


@router.post("/me/waitlist/offers/{oid}/accept")
def my_offer_accept(request: Request, oid: int, body: AcceptIn):
    t = current_tenant(request)
    u = require_user(request, t, {"client"})
    try:
        a = waitlist.accept(request.app.state.db, t, oid, u, body.lang)
    except booking.BookingError as e:
        _err(e)
    return {"id": a["id"], "date": a["date"], "time": a["time"], "doctor": pick(a, "doctor_name", body.lang)}


# --- Панель ---------------------------------------------------------------------

@router.get("/admin/waitlist")
def admin_waitlist(request: Request, lang: str = "ru"):
    t, u = staff(request)
    db = request.app.state.db
    waitlist.expire_old(db, t)
    where, args = "w.tenant_id = ? AND w.status IN ('active', 'booked') AND w.created_at >= datetime('now', '-60 days')", [t["id"]]
    if u["role"] == "surgeon":
        where += " AND (w.doctor_id IS NULL OR w.doctor_id = ?)"
        args.append(u["doctor_id"])
    rows = db.all(_SELECT + f"WHERE {where} ORDER BY w.status = 'booked', w.date_from, w.id", *args)
    return [_entry_out(db, t, w, lang) | {"client_name": w["client_name"], "client_phone": w["client_phone"]} for w in rows]


@router.delete("/admin/waitlist/{wid}")
def admin_waitlist_cancel(request: Request, wid: int):
    t, u = staff(request)
    request.app.state.db.run("UPDATE waitlist SET status = 'cancelled' WHERE id = ? AND tenant_id = ?", wid, t["id"])
    return {"ok": True}


class VideoIn(BaseModel):
    on: bool


@router.post("/admin/appointments/{appt_id}/video")
def admin_video(request: Request, appt_id: int, body: VideoIn):
    t, u = staff(request)
    db = request.app.state.db
    check_appt_access(db, t, u, appt_id)
    video.set_video(db, t, appt_id, body.on)
    return appt_out(booking.get_appointment(db, t, appt_id))
