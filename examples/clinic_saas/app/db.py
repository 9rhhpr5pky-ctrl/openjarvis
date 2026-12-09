"""Хранилище: SQLite (для демо и небольших клиник).

Каждая таблица с данными клиники содержит ``tenant_id`` — так одна
установка обслуживает несколько клиник (SaaS). Все запросы в коде
фильтруют по ``tenant_id``.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS tenants (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    slug        TEXT NOT NULL UNIQUE,
    domain      TEXT UNIQUE,                     -- clinic.kz, привязанный домен
    name        TEXT NOT NULL,
    plan        TEXT NOT NULL DEFAULT 'start',   -- start | pro | business
    settings    TEXT NOT NULL DEFAULT '{}',      -- JSON: контакты, тексты, правила записи
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id     INTEGER NOT NULL REFERENCES tenants(id),
    role          TEXT NOT NULL,                 -- client | surgeon | admin
    login         TEXT NOT NULL,                 -- телефон клиента или логин сотрудника
    name          TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    doctor_id     INTEGER REFERENCES doctors(id),-- для роли surgeon
    lang          TEXT NOT NULL DEFAULT 'ru',
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (tenant_id, login)
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash  TEXT PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    expires_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS doctors (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id     INTEGER NOT NULL REFERENCES tenants(id),
    name_ru       TEXT NOT NULL,
    name_kk       TEXT NOT NULL DEFAULT '',
    title_ru      TEXT NOT NULL DEFAULT '',
    title_kk      TEXT NOT NULL DEFAULT '',
    bio_ru        TEXT NOT NULL DEFAULT '',
    bio_kk        TEXT NOT NULL DEFAULT '',
    experience    INTEGER NOT NULL DEFAULT 0,    -- стаж, лет
    photo_url     TEXT NOT NULL DEFAULT '',
    slot_minutes  INTEGER NOT NULL DEFAULT 30,
    work_start    TEXT NOT NULL DEFAULT '10:00',
    work_end      TEXT NOT NULL DEFAULT '18:00',
    break_start   TEXT NOT NULL DEFAULT '',
    break_end     TEXT NOT NULL DEFAULT '',
    work_days     TEXT NOT NULL DEFAULT '1,2,3,4,5', -- 1=Пн ... 7=Вс
    sort          INTEGER NOT NULL DEFAULT 0,
    active        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS services (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id     INTEGER NOT NULL REFERENCES tenants(id),
    category_ru   TEXT NOT NULL DEFAULT '',
    category_kk   TEXT NOT NULL DEFAULT '',
    name_ru       TEXT NOT NULL,
    name_kk       TEXT NOT NULL DEFAULT '',
    desc_ru       TEXT NOT NULL DEFAULT '',
    desc_kk       TEXT NOT NULL DEFAULT '',
    price_from    INTEGER NOT NULL DEFAULT 0,    -- тенге
    price_to      INTEGER NOT NULL DEFAULT 0,    -- 0 = цена «от»
    duration_ru   TEXT NOT NULL DEFAULT '',      -- длительность операции, текст
    duration_kk   TEXT NOT NULL DEFAULT '',
    sort          INTEGER NOT NULL DEFAULT 0,
    active        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS doctor_services (
    doctor_id   INTEGER NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
    service_id  INTEGER NOT NULL REFERENCES services(id) ON DELETE CASCADE,
    PRIMARY KEY (doctor_id, service_id)
);

CREATE TABLE IF NOT EXISTS appointments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id    INTEGER NOT NULL REFERENCES tenants(id),
    doctor_id    INTEGER NOT NULL REFERENCES doctors(id),
    service_id   INTEGER REFERENCES services(id),
    client_id    INTEGER REFERENCES users(id),
    date         TEXT NOT NULL,                  -- YYYY-MM-DD
    time         TEXT NOT NULL,                  -- HH:MM
    name         TEXT NOT NULL,
    phone        TEXT NOT NULL,
    comment      TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'booked', -- booked | cancelled | done | no_show
    source       TEXT NOT NULL DEFAULT 'online', -- online | admin | assistant
    lang         TEXT NOT NULL DEFAULT 'ru',
    consent_at   TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at   TEXT
);

-- Защита от двойной записи: один врач — одно активное время.
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_slot
    ON appointments(doctor_id, date, time) WHERE status = 'booked';
CREATE INDEX IF NOT EXISTS ix_appt_tenant_date ON appointments(tenant_id, date);
CREATE INDEX IF NOT EXISTS ix_appt_client ON appointments(client_id);

-- Ручные изменения расписания.
-- kind='closed': закрыть день (time NULL) или слот; doctor_id NULL = вся клиника.
-- kind='open'  : открыть нерабочий день (time NULL) или дополнительный слот.
CREATE TABLE IF NOT EXISTS slot_overrides (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id  INTEGER NOT NULL REFERENCES tenants(id),
    doctor_id  INTEGER REFERENCES doctors(id),
    date       TEXT NOT NULL,
    time       TEXT,
    kind       TEXT NOT NULL,
    reason     TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_override ON slot_overrides(tenant_id, date);
"""

# Колонки, добавленные после первой версии: старые базы обновляются при запуске.
MIGRATIONS = [
    ("appointments", "staff_note", "TEXT NOT NULL DEFAULT ''"),   # заметка клиники, клиент не видит
]

_local = threading.local()


def add_column(db, table: str, column: str, ddl: str) -> None:
    """Добавляет колонку в таблицу модуля, если её ещё нет (простая миграция)."""
    cols = {r[1] for r in db.conn.execute(f"PRAGMA table_info({table})")}
    if column not in cols:
        db.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def db_path() -> str:
    return os.environ.get("DB_PATH", str(Path(__file__).resolve().parent.parent / "data" / "clinic.db"))


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or db_path()
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    for table, column, ddl in MIGRATIONS:
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    return conn


class Database:
    """Тонкая обёртка: одно соединение на процесс + блокировка на запись."""

    def __init__(self, path: str | None = None):
        self.conn = connect(path)
        self.lock = threading.RLock()

    # Одно соединение используют потоки FastAPI: и чтение, и запись — под блокировкой,
    # иначе параллельные запросы (например, несколько фото сразу) ломают курсор SQLite.
    def one(self, sql: str, *args) -> dict | None:
        with self.lock:
            row = self.conn.execute(sql, args).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, *args) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def run(self, sql: str, *args) -> int:
        with self.lock:
            cur = self.conn.execute(sql, args)
            return cur.lastrowid

    @contextmanager
    def tx(self):
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            else:
                self.conn.execute("COMMIT")
