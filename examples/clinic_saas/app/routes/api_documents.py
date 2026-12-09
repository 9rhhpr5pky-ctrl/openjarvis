"""API документов: смета «под ключ» и электронное согласие."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .. import consult, documents, notify
from ..auth import RateLimiter, client_ip, require_user, verify_password
from ..plans import has_feature
from ..tenancy import current_tenant
from .api_medcard import _client_by_phone

router = APIRouter(prefix="/api")
sign_limiter = RateLimiter(limit=10, window=600)


def _err(e: consult.ConsultError):
    raise HTTPException(400, {"code": e.code, "message": str(e)})


def _tenant(request: Request) -> dict:
    t = current_tenant(request)
    if not has_feature(t, "documents"):
        raise HTTPException(403, {"code": "plan", "message": "Документы недоступны на тарифе клиники"})
    return t


def _staff(request: Request) -> tuple[dict, dict]:
    t = _tenant(request)
    return t, require_user(request, t, {"admin", "surgeon"})


def _visible(u: dict, row: dict) -> bool:
    return u["role"] == "admin" or row["doctor_id"] == u["doctor_id"] or row["created_by"] == u["id"]


def _not_found():
    raise HTTPException(404, {"code": "not_found", "message": "Документ не найден"})


def _refs(db, t: dict, service_id: int | None, doctor_id: int | None) -> tuple[dict | None, dict | None]:
    s = service_id and db.one("SELECT * FROM services WHERE id = ? AND tenant_id = ?", service_id, t["id"])
    d = doctor_id and db.one("SELECT * FROM doctors WHERE id = ? AND tenant_id = ?", doctor_id, t["id"])
    return s or None, d or None


# --- Панель: сметы ------------------------------------------------------------------

class EstimateNew(BaseModel):
    phone: str = Field(max_length=30)
    service_id: int | None = None
    doctor_id: int | None = None
    lang: str = "ru"


@router.post("/admin/estimates")
def estimate_create(request: Request, body: EstimateNew):
    t, u = _staff(request)
    db = request.app.state.db
    c = _client_by_phone(db, t, body.phone)
    doctor_id = u["doctor_id"] if u["role"] == "surgeon" else body.doctor_id
    s, d = _refs(db, t, body.service_id, doctor_id)
    items, total = documents.clean_items(documents.default_items(s, body.lang))
    sname = s and (s["name_kk"] if body.lang == "kk" and s["name_kk"] else s["name_ru"])
    title = "Смета: " + (sname or ("ота" if body.lang == "kk" else "операция"))
    eid = db.run("INSERT INTO estimates(tenant_id, client_id, doctor_id, service_id, title, items, total, valid_until, created_by) "
                 "VALUES (?,?,?,?,?,?,?,?,?)", t["id"], c["id"], d and d["id"], s and s["id"], title,
                 json.dumps(items, ensure_ascii=False), total, documents.default_valid_until(t), u["id"])
    return {"id": eid}


def _list(db, t, u, table: str) -> list[dict]:
    where, args = ["x.tenant_id = ?"], [t["id"]]
    if u["role"] == "surgeon":
        where.append("(x.doctor_id = ? OR x.created_by = ?)")
        args += [u["doctor_id"], u["id"]]
    return db.all(f"SELECT x.*, u.name AS client_name, u.login AS client_phone FROM {table} x "
                  f"JOIN users u ON u.id = x.client_id WHERE {' AND '.join(where)} ORDER BY x.id DESC LIMIT 300", *args)


@router.get("/admin/estimates")
def estimate_list(request: Request):
    t, u = _staff(request)
    return [documents.estimate_out(r) | {"client_name": r["client_name"], "client_phone": r["client_phone"]}
            for r in _list(request.app.state.db, t, u, "estimates")]


def _estimate(db, t, u, eid) -> dict:
    r = db.one("SELECT x.*, u.name AS client_name, u.login AS client_phone FROM estimates x JOIN users u ON u.id = x.client_id "
               "WHERE x.id = ? AND x.tenant_id = ?", eid, t["id"])
    if not r or not _visible(u, r):
        _not_found()
    return r


@router.get("/admin/estimates/{eid}")
def estimate_get(request: Request, eid: int):
    t, u = _staff(request)
    r = _estimate(request.app.state.db, t, u, eid)
    return documents.estimate_out(r) | {"client_name": r["client_name"], "client_phone": r["client_phone"]}


class EstimateIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    items: list[dict]
    valid_until: str | None = None
    notes: str = Field("", max_length=3000)


@router.put("/admin/estimates/{eid}")
def estimate_save(request: Request, eid: int, body: EstimateIn):
    t, u = _staff(request)
    db = request.app.state.db
    r = _estimate(db, t, u, eid)
    if r["status"] == "accepted":
        raise HTTPException(409, {"code": "locked", "message": "Смета уже принята пациентом — создайте новую"})
    try:
        items, total = documents.clean_items(body.items)
        valid = documents.check_date(body.valid_until)
    except consult.ConsultError as e:
        _err(e)
    # Изменённая отправленная смета снова ждёт решения пациента.
    status = "sent" if r["status"] in ("sent", "declined") else r["status"]
    db.run("UPDATE estimates SET title = ?, items = ?, total = ?, valid_until = ?, notes = ?, status = ?, "
           "updated_at = datetime('now') WHERE id = ?", body.title.strip(), json.dumps(items, ensure_ascii=False),
           total, valid, body.notes.strip(), status, eid)
    return {"ok": True, "total": total}


@router.post("/admin/estimates/{eid}/send")
def estimate_send(request: Request, eid: int):
    t, u = _staff(request)
    db = request.app.state.db
    r = _estimate(db, t, u, eid)
    if r["status"] == "accepted":
        raise HTTPException(409, {"code": "locked", "message": "Смета уже принята"})
    db.run("UPDATE estimates SET status = 'sent', updated_at = datetime('now') WHERE id = ?", eid)
    return {"ok": True}


@router.delete("/admin/estimates/{eid}")
def estimate_delete(request: Request, eid: int):
    t, u = _staff(request)
    db = request.app.state.db
    r = _estimate(db, t, u, eid)
    if r["status"] == "accepted" and u["role"] != "admin":
        raise HTTPException(403, {"code": "forbidden", "message": "Принятую смету удаляет администратор"})
    db.run("DELETE FROM estimates WHERE id = ?", eid)
    return {"ok": True}


# --- Панель: согласия ---------------------------------------------------------------

class ConsentNew(BaseModel):
    phone: str = Field(max_length=30)
    service_id: int | None = None
    doctor_id: int | None = None
    title: str = Field("", max_length=200)
    body: str = Field("", max_length=20000)
    lang: str = "ru"


@router.get("/admin/consents/template")
def consent_template(request: Request, phone: str, service_id: int | None = None, doctor_id: int | None = None,
                     lang: str = "ru"):
    t, u = _staff(request)
    db = request.app.state.db
    c = _client_by_phone(db, t, phone)
    s, d = _refs(db, t, service_id, u["doctor_id"] if u["role"] == "surgeon" else doctor_id)
    if not s:
        raise HTTPException(400, {"code": "no_service", "message": "Выберите операцию — она подставится в текст согласия"})
    k = "kk" if lang == "kk" else "ru"
    procedure = s and ((s["name_kk"] if k == "kk" and s["name_kk"] else s["name_ru"]))
    doctor = d and ((d["name_kk"] if k == "kk" and d["name_kk"] else d["name_ru"]))
    title = "Ақпараттандырылған келісім" if k == "kk" else "Информированное добровольное согласие"
    return {"title": f"{title}: {procedure}",
            "body": documents.consent_text(t, patient=c["name"], procedure=procedure, doctor=doctor or "", lang=k)}


@router.post("/admin/consents")
def consent_create(request: Request, body: ConsentNew):
    t, u = _staff(request)
    db = request.app.state.db
    c = _client_by_phone(db, t, body.phone)
    doctor_id = u["doctor_id"] if u["role"] == "surgeon" else body.doctor_id
    s, d = _refs(db, t, body.service_id, doctor_id)
    if len(body.body.strip()) < 50 or len(body.title.strip()) < 3:
        raise HTTPException(400, {"code": "short", "message": "Заполните название и текст согласия"})
    title, text = body.title.strip(), body.body.strip()
    cid = db.run("INSERT INTO consents(tenant_id, client_id, doctor_id, service_id, title, body, body_hash, created_by) "
                 "VALUES (?,?,?,?,?,?,?,?)", t["id"], c["id"], d and d["id"], s and s["id"], title, text,
                 documents.text_hash(title, text), u["id"])
    return {"id": cid}


@router.get("/admin/consents")
def consent_list(request: Request):
    t, u = _staff(request)
    return [documents.consent_out(r) | {"client_name": r["client_name"], "client_phone": r["client_phone"]}
            for r in _list(request.app.state.db, t, u, "consents")]


@router.delete("/admin/consents/{cid}")
def consent_delete(request: Request, cid: int):
    t, u = _staff(request)
    db = request.app.state.db
    r = db.one("SELECT * FROM consents WHERE id = ? AND tenant_id = ?", cid, t["id"])
    if not r or not _visible(u, r):
        _not_found()
    if r["status"] == "signed":
        raise HTTPException(409, {"code": "signed", "message": "Подписанное согласие нельзя удалить"})
    db.run("DELETE FROM consents WHERE id = ?", cid)
    return {"ok": True}


# --- Пациент ----------------------------------------------------------------------

def _client(request: Request) -> tuple[dict, dict]:
    t = _tenant(request)
    return t, require_user(request, t, {"client"})


@router.get("/me/documents")
def my_documents(request: Request):
    t, u = _client(request)
    db = request.app.state.db
    est = db.all("SELECT * FROM estimates WHERE tenant_id = ? AND client_id = ? AND status != 'draft' ORDER BY id DESC",
                 t["id"], u["id"])
    con = db.all("SELECT * FROM consents WHERE tenant_id = ? AND client_id = ? ORDER BY status = 'signed', id DESC",
                 t["id"], u["id"])
    return {"estimates": [documents.estimate_out(r) for r in est], "consents": [documents.consent_out(r) for r in con]}


class DecisionIn(BaseModel):
    accept: bool
    comment: str = Field("", max_length=2000)


@router.post("/me/estimates/{eid}/decision")
def my_estimate_decision(request: Request, eid: int, body: DecisionIn):
    t, u = _client(request)
    db = request.app.state.db
    r = db.one("SELECT * FROM estimates WHERE id = ? AND tenant_id = ? AND client_id = ? AND status != 'draft'",
               eid, t["id"], u["id"])
    if not r:
        _not_found()
    if r["status"] == "accepted":
        raise HTTPException(409, {"code": "locked", "message": "Смета уже принята"})
    db.run("UPDATE estimates SET status = ?, client_comment = ?, decided_at = datetime('now') WHERE id = ?",
           "accepted" if body.accept else "declined", body.comment.strip(), eid)
    notify.send(t, (f"✅ {u['name']} принял(а) смету «{r['title']}» на {r['total']:,} ₸".replace(",", " ") if body.accept
                    else f"❓ {u['name']} задал(а) вопрос по смете «{r['title']}»: {body.comment.strip()[:300]}"))
    return {"ok": True}


class SignIn(BaseModel):
    full_name: str = Field(min_length=5, max_length=150)
    password: str = Field(max_length=128)
    agree: bool


@router.post("/me/consents/{cid}/sign")
def my_consent_sign(request: Request, cid: int, body: SignIn):
    t, u = _client(request)
    db = request.app.state.db
    sign_limiter.check(f"{t['id']}:{u['id']}")
    r = db.one("SELECT * FROM consents WHERE id = ? AND tenant_id = ? AND client_id = ?", cid, t["id"], u["id"])
    if not r:
        _not_found()
    if r["status"] == "signed":
        raise HTTPException(409, {"code": "signed", "message": "Согласие уже подписано"})
    if not body.agree:
        raise HTTPException(400, {"code": "not_read", "message": "Подтвердите, что прочитали текст"})
    pw = db.one("SELECT password_hash FROM users WHERE id = ?", u["id"])["password_hash"]
    if not verify_password(body.password, pw):
        raise HTTPException(401, {"code": "bad_password", "message": "Неверный пароль"})
    if documents.text_hash(r["title"], r["body"]) != r["body_hash"]:
        raise HTTPException(409, {"code": "tampered", "message": "Текст документа изменён — обратитесь в клинику"})
    db.run("UPDATE consents SET status = 'signed', signed_at = datetime('now'), signed_name = ?, signed_ip = ?, "
           "signed_ua = ? WHERE id = ? AND status = 'pending'", " ".join(body.full_name.split()), client_ip(request),
           (request.headers.get("user-agent") or "")[:300], cid)
    notify.send(t, f"✍️ {u['name']} подписал(а) согласие «{r['title']}»")
    return {"ok": True}
