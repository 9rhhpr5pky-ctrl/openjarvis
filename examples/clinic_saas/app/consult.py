"""Фото-консультации: заявки клиентов с фото и переписка с хирургом.

Как защищены фото:
- лежат в закрытой папке (``PRIVATE_DIR``), которая НЕ раздаётся как статика;
- зашифрованы (AES-256-GCM) ключом ``PHOTO_KEY`` или ключом из ``SECRET_KEY``;
- при загрузке пересохраняются в JPEG: убираются EXIF/GPS и прочие метаданные,
  размер уменьшается до 2000 px;
- отдаются только через API после проверки: владелец-клиент или сотрудник клиники
  (хирург — только свои и ещё не назначенные заявки);
- каждый просмотр заявки сотрудником записывается в журнал.
"""

from __future__ import annotations

import base64
import hashlib
import io
import os
import secrets
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PIL import Image, ImageOps, UnidentifiedImageError

SCHEMA = """
CREATE TABLE IF NOT EXISTS consultations (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id    INTEGER NOT NULL REFERENCES tenants(id),
    client_id    INTEGER NOT NULL REFERENCES users(id),
    doctor_id    INTEGER REFERENCES doctors(id),   -- NULL = любой хирург
    service_id   INTEGER REFERENCES services(id),
    name         TEXT NOT NULL,
    phone        TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'new',      -- new (ждёт ответа) | answered | closed
    lang         TEXT NOT NULL DEFAULT 'ru',
    consent_at   TEXT NOT NULL,
    client_unread INTEGER NOT NULL DEFAULT 0,      -- есть ответ, который клиент не видел
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_consult_tenant ON consultations(tenant_id, status);
CREATE INDEX IF NOT EXISTS ix_consult_client ON consultations(client_id);

CREATE TABLE IF NOT EXISTS consult_messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    consultation_id INTEGER NOT NULL REFERENCES consultations(id) ON DELETE CASCADE,
    author          TEXT NOT NULL,                 -- client | staff
    user_id         INTEGER REFERENCES users(id),
    author_name     TEXT NOT NULL DEFAULT '',
    text            TEXT NOT NULL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS consult_photos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id       INTEGER NOT NULL REFERENCES tenants(id),
    consultation_id INTEGER NOT NULL REFERENCES consultations(id) ON DELETE CASCADE,
    file            TEXT NOT NULL,                 -- случайное имя, без данных клиента
    width           INTEGER NOT NULL,
    height          INTEGER NOT NULL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS consult_audit (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id       INTEGER NOT NULL,
    consultation_id INTEGER NOT NULL,
    user_id         INTEGER,
    user_name       TEXT NOT NULL DEFAULT '',
    action          TEXT NOT NULL,                 -- view | reply | status | assign | delete
    at              TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

MAX_PHOTOS = 6
MAX_UPLOAD = 15 * 1024 * 1024        # исходный файл с телефона
MAX_SIDE = 2000                      # после обработки
THUMB_SIDE = 480
MAX_OPEN_PER_CLIENT = 3              # одновременно открытых заявок
Image.MAX_IMAGE_PIXELS = 60_000_000  # защита от «бомб» из огромных картинок


class ConsultError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


ANGLES = ("front", "profile_left", "profile_right", "three_quarter", "body", "")


def ensure_schema(db) -> None:
    from .db import add_column
    db.conn.executescript(SCHEMA)
    add_column(db, "consult_photos", "angle", "TEXT NOT NULL DEFAULT ''")
    add_column(db, "consult_photos", "quality", "TEXT NOT NULL DEFAULT ''")


def clean_angles(angles: list[str] | None, n: int) -> list[str]:
    angles = list(angles or [])[:n] + [""] * max(0, n - len(angles or []))
    return [a if a in ANGLES else "" for a in angles]


# --- Хранилище ----------------------------------------------------------------

def private_dir() -> Path:
    return Path(os.environ.get("PRIVATE_DIR", Path(__file__).resolve().parent.parent / "data" / "private"))


def _key() -> bytes:
    raw = os.environ.get("PHOTO_KEY")
    if raw:
        key = base64.b64decode(raw)
        if len(key) != 32:
            raise RuntimeError("PHOTO_KEY: нужно 32 байта в base64")
        return key
    secret = os.environ.get("SECRET_KEY", "dev-secret")
    return hashlib.sha256(b"clinic-photo-key:" + secret.encode()).digest()


def _path(tenant: dict, name: str) -> Path:
    return private_dir() / tenant["slug"] / "consult" / name


def _encrypt(data: bytes, aad: bytes) -> bytes:
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(_key()).encrypt(nonce, data, aad)


def _decrypt(blob: bytes, aad: bytes) -> bytes:
    return AESGCM(_key()).decrypt(blob[:12], blob[12:], aad)


def process_image(data: bytes) -> tuple[bytes, bytes, int, int]:
    """Проверяет, что это изображение, поворачивает по EXIF, убирает метаданные.

    Возвращает (jpeg, миниатюра, ширина, высота).
    """
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError):
        raise ConsultError("bad_image", "Нужна фотография в формате JPG, PNG или WebP")
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        rgba = img.convert("RGBA")
        bg.paste(rgba, mask=rgba.getchannel("A"))
        img = bg
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)

    def jpeg(im: Image.Image, q: int) -> bytes:
        out = io.BytesIO()
        im.save(out, "JPEG", quality=q, optimize=True)  # без exif= → метаданные не сохраняются
        return out.getvalue()

    thumb = img.copy()
    thumb.thumbnail((THUMB_SIDE, THUMB_SIDE), Image.LANCZOS)
    return jpeg(img, 86), jpeg(thumb, 80), img.width, img.height


# Пороги проверки качества (подобраны так, чтобы ругаться только на явный брак).
DARK, BRIGHT, BLUR, SMALL = 50, 220, 12.0, 700
QUALITY_ISSUES = ("dark", "bright", "blurry", "small")


def quality(jpeg: bytes) -> list[str]:
    """Быстрая проверка без AI: темно, пересвет, смаз, маленькое разрешение."""
    from PIL import ImageFilter, ImageStat
    img = Image.open(io.BytesIO(jpeg)).convert("L")
    issues = []
    if min(img.size) < SMALL:
        issues.append("small")
    img.thumbnail((256, 256))
    mean = ImageStat.Stat(img).mean[0]
    if mean < DARK:
        issues.append("dark")
    elif mean > BRIGHT:
        issues.append("bright")
    lap = img.filter(ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), scale=1, offset=128))
    if ImageStat.Stat(lap).var[0] < BLUR and "dark" not in issues:
        issues.append("blurry")
    return issues


def read_photo(tenant: dict, photo: dict, thumb: bool = False) -> bytes:
    name = photo["file"]
    suffix, kind = (".t.bin", b":thumb") if thumb else (".bin", b":full")
    blob = _path(tenant, name + suffix).read_bytes()
    return _decrypt(blob, f"{tenant['id']}:{name}".encode() + kind)


def delete_files(tenant: dict, photos: list[dict]) -> None:
    for p in photos:
        for suffix in (".bin", ".t.bin"):
            try:
                _path(tenant, p["file"] + suffix).unlink()
            except FileNotFoundError:
                pass


# --- Заявки -------------------------------------------------------------------

def open_count(db, tenant: dict, client_id: int) -> int:
    return db.one("SELECT COUNT(*) AS n FROM consultations WHERE tenant_id = ? AND client_id = ? "
                  "AND status != 'closed'", tenant["id"], client_id)["n"]


def create(db, tenant: dict, *, client: dict, name: str, phone: str, description: str,
           service_id: int | None, doctor_id: int | None, lang: str, photos: list[bytes],
           angles: list[str] | None = None) -> int:
    description = description.strip()
    if len(description) < 10:
        raise ConsultError("short", "Опишите, пожалуйста, что хотите исправить (хотя бы пару предложений)")
    if not photos:
        raise ConsultError("no_photos", "Добавьте хотя бы одно фото")
    if len(photos) > MAX_PHOTOS:
        raise ConsultError("too_many_photos", f"Не больше {MAX_PHOTOS} фото")
    if open_count(db, tenant, client["id"]) >= MAX_OPEN_PER_CLIENT:
        raise ConsultError("too_many", "У вас уже есть открытые консультации — дождитесь ответа хирурга")
    if service_id and not db.one("SELECT 1 FROM services WHERE id = ? AND tenant_id = ? AND active = 1",
                                 service_id, tenant["id"]):
        service_id = None
    if doctor_id and not db.one("SELECT 1 FROM doctors WHERE id = ? AND tenant_id = ? AND active = 1",
                                doctor_id, tenant["id"]):
        doctor_id = None
    # Сначала обрабатываем все фото: если одно битое — заявку не создаём.
    processed = [process_image(p) for p in photos]
    with db.tx():
        cid = db.run("INSERT INTO consultations(tenant_id, client_id, doctor_id, service_id, name, phone, lang, "
                     "consent_at) VALUES (?,?,?,?,?,?,?, datetime('now'))",
                     tenant["id"], client["id"], doctor_id, service_id, name.strip(), phone,
                     lang if lang in ("ru", "kk") else "ru")
        db.run("INSERT INTO consult_messages(consultation_id, author, user_id, author_name, text) "
               "VALUES (?, 'client', ?, ?, ?)", cid, client["id"], name.strip(), description)
    try:
        for (full, thumb, w, h), angle in zip(processed, clean_angles(angles, len(processed))):
            _store(db, tenant, cid, full, thumb, w, h, angle)
    except Exception:
        remove(db, tenant, cid)
        raise
    from . import notify
    notify.send(tenant, f"📷 Новая фото-консультация: {name.strip()}, {phone} ({len(processed)} фото). Ответьте в панели.")
    return cid


def write_files(tenant: dict, full: bytes, thumb: bytes) -> str:
    """Шифрует и сохраняет фото и миниатюру; возвращает случайное имя файла."""
    name = secrets.token_hex(16)
    _path(tenant, "").mkdir(parents=True, exist_ok=True)
    aad = f"{tenant['id']}:{name}".encode()
    _path(tenant, name + ".bin").write_bytes(_encrypt(full, aad + b":full"))
    _path(tenant, name + ".t.bin").write_bytes(_encrypt(thumb, aad + b":thumb"))
    return name


def _store(db, tenant, cid, full, thumb, w, h, angle: str = "") -> int:
    name = write_files(tenant, full, thumb)
    return db.run("INSERT INTO consult_photos(tenant_id, consultation_id, file, width, height, angle, quality) "
                  "VALUES (?,?,?,?,?,?,?)", tenant["id"], cid, name, w, h, angle, ",".join(quality(full)))


def get(db, tenant: dict, cid: int) -> dict | None:
    return db.one("SELECT c.*, d.name_ru AS doctor_name_ru, d.name_kk AS doctor_name_kk, "
                  "s.name_ru AS service_name_ru, s.name_kk AS service_name_kk FROM consultations c "
                  "LEFT JOIN doctors d ON d.id = c.doctor_id LEFT JOIN services s ON s.id = c.service_id "
                  "WHERE c.id = ? AND c.tenant_id = ?", cid, tenant["id"])


def messages(db, cid: int) -> list[dict]:
    return db.all("SELECT id, author, author_name, text, created_at FROM consult_messages "
                  "WHERE consultation_id = ? ORDER BY id", cid)


def photos(db, cid: int) -> list[dict]:
    return db.all("SELECT * FROM consult_photos WHERE consultation_id = ? ORDER BY id", cid)


def add_message(db, consultation: dict, *, author: str, user: dict, text: str) -> None:
    text = text.strip()
    if not text:
        raise ConsultError("empty", "Пустое сообщение")
    if consultation["status"] == "closed" and author == "client":
        raise ConsultError("closed", "Консультация закрыта — создайте новую или запишитесь на приём")
    with db.tx():
        db.run("INSERT INTO consult_messages(consultation_id, author, user_id, author_name, text) VALUES (?,?,?,?,?)",
               consultation["id"], author, user["id"], user["name"], text)
        if author == "staff":
            db.run("UPDATE consultations SET status = CASE WHEN status = 'closed' THEN 'closed' ELSE 'answered' END, "
                   "client_unread = 1, updated_at = datetime('now') WHERE id = ?", consultation["id"])
        else:
            db.run("UPDATE consultations SET status = 'new', updated_at = datetime('now') WHERE id = ?",
                   consultation["id"])


def audit(db, tenant: dict, cid: int, user: dict, action: str) -> None:
    db.run("INSERT INTO consult_audit(tenant_id, consultation_id, user_id, user_name, action) VALUES (?,?,?,?,?)",
           tenant["id"], cid, user["id"], user["name"], action)


def remove(db, tenant: dict, cid: int) -> None:
    files = photos(db, cid)
    with db.tx():
        db.run("DELETE FROM consult_photos WHERE consultation_id = ?", cid)
        db.run("DELETE FROM consult_messages WHERE consultation_id = ?", cid)
        db.run("DELETE FROM consultations WHERE id = ? AND tenant_id = ?", cid, tenant["id"])
    delete_files(tenant, files)
