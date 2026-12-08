"""Хранилище: SQLite (WAL) для демо, схема переносится в PostgreSQL 1:1.

Платформа одна (агрегатор), к ней подключаются таксопарки-партнёры:
водитель и машина принадлежат парку, парк получает свою панель и
платит платформе комиссию с поездок.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS cities (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    slug      TEXT NOT NULL UNIQUE,
    name_ru   TEXT NOT NULL,
    name_kk   TEXT NOT NULL,
    lat       REAL NOT NULL,
    lng       REAL NOT NULL,
    active    INTEGER NOT NULL DEFAULT 1
);

-- Тарифы задаются по городу: в Алматы и Шымкенте цены разные.
CREATE TABLE IF NOT EXISTS tariffs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    city_id       INTEGER NOT NULL REFERENCES cities(id),
    code          TEXT NOT NULL,                 -- econom | comfort | business | minivan
    name_ru       TEXT NOT NULL,
    name_kk       TEXT NOT NULL,
    base          INTEGER NOT NULL,              -- посадка, ₸
    per_km        INTEGER NOT NULL,
    per_min       INTEGER NOT NULL,
    min_fare      INTEGER NOT NULL,
    free_wait_min INTEGER NOT NULL DEFAULT 3,
    wait_per_min  INTEGER NOT NULL DEFAULT 40,
    seats         INTEGER NOT NULL DEFAULT 4,
    sort          INTEGER NOT NULL DEFAULT 0,
    active        INTEGER NOT NULL DEFAULT 1,
    UNIQUE (city_id, code)
);

-- Популярные места для быстрого выбора адреса (аэропорт, вокзал, ТРЦ).
CREATE TABLE IF NOT EXISTS places (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    city_id  INTEGER NOT NULL REFERENCES cities(id),
    name_ru  TEXT NOT NULL,
    name_kk  TEXT NOT NULL,
    lat      REAL NOT NULL,
    lng      REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS parks (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    city_id        INTEGER NOT NULL REFERENCES cities(id),
    name           TEXT NOT NULL,
    bin            TEXT NOT NULL DEFAULT '',     -- БИН компании
    phone          TEXT NOT NULL DEFAULT '',
    commission_pct REAL NOT NULL DEFAULT 10,     -- комиссия платформы, %
    active         INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    role          TEXT NOT NULL,                 -- passenger | driver | park | admin
    login         TEXT NOT NULL UNIQUE,          -- телефон +7XXXXXXXXXX или логин сотрудника
    name          TEXT NOT NULL DEFAULT '',
    password_hash TEXT,                          -- у пассажиров NULL: вход по SMS-коду
    park_id       INTEGER REFERENCES parks(id),  -- для driver и park
    city_id       INTEGER REFERENCES cities(id),
    lang          TEXT NOT NULL DEFAULT 'ru',
    bot           INTEGER NOT NULL DEFAULT 0,    -- демо-водитель под управлением симулятора
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash  TEXT PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    expires_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS otp_codes (
    phone       TEXT PRIMARY KEY,
    code_hash   TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    attempts    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS cars (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    driver_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
    park_id   INTEGER NOT NULL REFERENCES parks(id),
    make      TEXT NOT NULL,
    model     TEXT NOT NULL,
    color_ru  TEXT NOT NULL DEFAULT '',
    color_kk  TEXT NOT NULL DEFAULT '',
    plate     TEXT NOT NULL,                     -- госномер, напр. 123 ABC 02
    year      INTEGER NOT NULL DEFAULT 2020,
    classes   TEXT NOT NULL DEFAULT 'econom'     -- тарифы, в которых машина работает
);

-- Текущее состояние водителя на линии.
CREATE TABLE IF NOT EXISTS driver_state (
    driver_id  INTEGER PRIMARY KEY REFERENCES users(id),
    online     INTEGER NOT NULL DEFAULT 0,
    lat        REAL,
    lng        REAL,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS orders (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    city_id        INTEGER NOT NULL REFERENCES cities(id),
    passenger_id   INTEGER REFERENCES users(id),
    phone          TEXT NOT NULL,
    name           TEXT NOT NULL DEFAULT '',
    tariff         TEXT NOT NULL,
    from_addr      TEXT NOT NULL,
    from_lat       REAL NOT NULL,
    from_lng       REAL NOT NULL,
    to_addr        TEXT NOT NULL DEFAULT '',
    to_lat         REAL,
    to_lng         REAL,
    distance_km    REAL NOT NULL DEFAULT 0,
    duration_min   INTEGER NOT NULL DEFAULT 0,
    route_path     TEXT,                         -- JSON [[lat, lng], ...] линии маршрута
    route_source   TEXT NOT NULL DEFAULT 'estimate', -- 2gis | estimate (по прямой)
    surge          REAL NOT NULL DEFAULT 1,
    price          INTEGER NOT NULL,             -- фиксированная цена при заказе, ₸
    wait_fee       INTEGER NOT NULL DEFAULT 0,   -- платное ожидание
    final_price    INTEGER,
    commission     INTEGER,                      -- доля платформы
    payment        TEXT NOT NULL DEFAULT 'cash', -- cash | card | kaspi
    comment        TEXT NOT NULL DEFAULT '',
    status         TEXT NOT NULL DEFAULT 'searching',
                   -- searching | accepted | arrived | in_trip | completed | cancelled
    driver_id      INTEGER REFERENCES users(id),
    car_id         INTEGER REFERENCES cars(id),
    source         TEXT NOT NULL DEFAULT 'app',  -- app | dispatch
    cancelled_by   TEXT,                         -- passenger | driver | dispatch | system
    rating         INTEGER,                      -- оценка водителю 1..5
    rating_comment TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL,
    accepted_at    TEXT,
    arrived_at     TEXT,
    started_at     TEXT,
    finished_at    TEXT
);

-- Водитель не может везти два заказа одновременно.
CREATE UNIQUE INDEX IF NOT EXISTS uq_driver_active
    ON orders(driver_id) WHERE status IN ('accepted', 'arrived', 'in_trip');
-- У пассажира один активный заказ.
CREATE UNIQUE INDEX IF NOT EXISTS uq_passenger_active
    ON orders(passenger_id) WHERE status IN ('searching', 'accepted', 'arrived', 'in_trip');
CREATE INDEX IF NOT EXISTS ix_orders_city_status ON orders(city_id, status);
CREATE INDEX IF NOT EXISTS ix_orders_driver ON orders(driver_id, finished_at);
"""


# Колонки, добавленные после первой версии: старые базы дополняются при запуске.
MIGRATIONS = [
    ("orders", "route_path", "TEXT"),
    ("orders", "route_source", "TEXT NOT NULL DEFAULT 'estimate'"),
]


def migrate(conn: sqlite3.Connection) -> None:
    for table, column, ddl in MIGRATIONS:
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def db_path() -> str:
    return os.environ.get("DB_PATH", str(Path(__file__).resolve().parent.parent / "data" / "taxi.db"))


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or db_path()
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    migrate(conn)
    return conn


class Database:
    """Одно соединение на процесс + блокировка на запись."""

    def __init__(self, path: str | None = None):
        self.conn = connect(path)
        self.lock = threading.RLock()

    def one(self, sql: str, *args) -> dict | None:
        with self.lock:
            row = self.conn.execute(sql, args).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, *args) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def run(self, sql: str, *args) -> int:
        """Возвращает lastrowid (для INSERT) — для UPDATE смотрите ``changes``."""
        with self.lock:
            return self.conn.execute(sql, args).lastrowid

    def changes(self, sql: str, *args) -> int:
        with self.lock:
            return self.conn.execute(sql, args).rowcount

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
