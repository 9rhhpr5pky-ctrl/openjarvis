"""API медкарты: анкета здоровья, паспорт импланта, оценка результата."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .. import medcard, recovery
from ..auth import normalize_phone, require_user
from ..tenancy import current_tenant

router = APIRouter(prefix="/api")


def _client_by_phone(db, t: dict, phone: str) -> dict:
    p = normalize_phone(phone)
    c = p and db.one("SELECT * FROM users WHERE tenant_id = ? AND login = ? AND role = 'client'", t["id"], p)
    if not c:
        raise HTTPException(404, {"code": "no_client", "message": "У пациента нет личного кабинета с этим номером"})
    return c


def surgeon_has_patient(db, t: dict, u: dict, client: dict) -> bool:
    """Хирург видит медкарту только своих пациентов."""
    if u["role"] == "admin":
        return True
    did = u["doctor_id"]
    return bool(
        db.one("SELECT 1 FROM appointments WHERE tenant_id = ? AND doctor_id = ? AND (client_id = ? OR phone = ?)",
               t["id"], did, client["id"], client["login"])
        or db.one("SELECT 1 FROM consultations WHERE tenant_id = ? AND client_id = ? AND (doctor_id IS NULL OR doctor_id = ?)",
                  t["id"], client["id"], did)
        or db.one("SELECT 1 FROM recoveries WHERE tenant_id = ? AND client_id = ? AND doctor_id = ?",
                  t["id"], client["id"], did))


def _staff_client(request: Request, phone: str) -> tuple[dict, dict, dict]:
    t = current_tenant(request)
    u = require_user(request, t, {"admin", "surgeon"})
    db = request.app.state.db
    c = _client_by_phone(db, t, phone)
    if not surgeon_has_patient(db, t, u, c):
        raise HTTPException(404, {"code": "no_client", "message": "Пациент не найден"})
    return t, u, c


# --- Анкета здоровья ----------------------------------------------------------------

@router.get("/medcard/form")
def form(lang: str = "ru"):
    return medcard.form_definition(lang)


@router.get("/me/health")
def my_health(request: Request):
    t = current_tenant(request)
    u = require_user(request, t, {"client"})
    return medcard.load_health(request.app.state.db, t, u["id"])


class HealthIn(BaseModel):
    answers: dict


@router.put("/me/health")
def save_my_health(request: Request, body: HealthIn):
    t = current_tenant(request)
    u = require_user(request, t, {"client"})
    data = medcard.save_health(request.app.state.db, t, u["id"], body.answers)
    return {"ok": True, "flags": medcard.flags(data)}


@router.get("/admin/medcard")
def staff_medcard(request: Request, phone: str, lang: str = "ru"):
    t, u, c = _staff_client(request, phone)
    db = request.app.state.db
    return {"client": {"name": c["name"], "phone": c["login"]},
            "health": medcard.health_summary(db, t, c["id"], lang),
            "implants": [medcard.implant_out(r, lang) for r in medcard.implants_of(db, t, c["id"])]}


# --- Паспорт импланта ---------------------------------------------------------------

class ImplantIn(BaseModel):
    phone: str = Field(max_length=30)
    recovery_id: int | None = None
    surgery_date: str
    kind: str = Field(min_length=2, max_length=120)
    manufacturer: str = Field(min_length=2, max_length=120)
    model: str = Field("", max_length=120)
    size: str = Field("", max_length=60)
    side: str = Field("", pattern=r"^(left|right|)$")
    serial: str = Field("", max_length=80)
    notes: str = Field("", max_length=1000)


@router.post("/admin/implants")
def add_implant(request: Request, body: ImplantIn):
    t, u, c = _staff_client(request, body.phone)
    db = request.app.state.db
    try:
        date.fromisoformat(body.surgery_date)
    except ValueError:
        raise HTTPException(400, {"code": "bad_date", "message": "Неверная дата операции"})
    doctor_id = u["doctor_id"]
    if body.recovery_id:
        r = recovery.get(db, t, body.recovery_id)
        if not r or r["client_id"] != c["id"]:
            raise HTTPException(404, {"code": "not_found", "message": "Сопровождение не найдено"})
        doctor_id = r["doctor_id"] or doctor_id
    iid = db.run("INSERT INTO implants(tenant_id, client_id, recovery_id, doctor_id, surgery_date, kind, manufacturer, "
                 "model, size, side, serial, notes, created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 t["id"], c["id"], body.recovery_id, doctor_id, body.surgery_date, body.kind.strip(),
                 body.manufacturer.strip(), body.model.strip(), body.size.strip(), body.side,
                 body.serial.strip(), body.notes.strip(), u["id"])
    return {"id": iid}


@router.get("/admin/implants")
def search_implants(request: Request, q: str = "", lang: str = "ru"):
    """Поиск по производителю, модели, серии/партии — например, при отзыве партии."""
    t = current_tenant(request)
    u = require_user(request, t, {"admin", "surgeon"})
    where, args = ["i.tenant_id = ?"], [t["id"]]
    if u["role"] == "surgeon":
        where.append("i.doctor_id = ?")
        args.append(u["doctor_id"])
    if q.strip():
        like = f"%{q.strip().lower()}%"
        where.append("(lower(i.manufacturer) LIKE ? OR lower(i.model) LIKE ? OR lower(i.serial) LIKE ? "
                     "OR lower(i.kind) LIKE ? OR u.login LIKE ? OR lower(u.name) LIKE ?)")
        args += [like] * 6
    rows = request.app.state.db.all(
        "SELECT i.*, u.name AS client_name, u.login AS client_phone, d.name_ru AS doctor_name_ru, d.name_kk AS doctor_name_kk "
        "FROM implants i JOIN users u ON u.id = i.client_id LEFT JOIN doctors d ON d.id = i.doctor_id "
        f"WHERE {' AND '.join(where)} ORDER BY i.surgery_date DESC, i.id DESC LIMIT 500", *args)
    return [medcard.implant_out(r, lang) for r in rows]


@router.delete("/admin/implants/{iid}")
def delete_implant(request: Request, iid: int):
    t = current_tenant(request)
    require_user(request, t, {"admin"})
    request.app.state.db.run("DELETE FROM implants WHERE id = ? AND tenant_id = ?", iid, t["id"])
    return {"ok": True}


@router.get("/me/implants")
def my_implants(request: Request, lang: str = "ru"):
    t = current_tenant(request)
    u = require_user(request, t, {"client"})
    return [medcard.implant_out(r, lang) for r in medcard.implants_of(request.app.state.db, t, u["id"])]
