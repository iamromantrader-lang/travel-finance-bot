"""Версионируемая схема хранения путешествий и операций."""

import aiosqlite

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY CHECK(id > 0)
);
CREATE TABLE IF NOT EXISTS user_settings (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    preferred_currency TEXT NOT NULL DEFAULT 'USD'
);
CREATE TABLE IF NOT EXISTS trips (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    destination_country TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    travelers INTEGER NOT NULL CHECK(travelers > 0),
    total TEXT NOT NULL,
    currency TEXT NOT NULL,
    destination_currency TEXT NOT NULL,
    reserve TEXT NOT NULL,
    archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0, 1)),
    active INTEGER NOT NULL DEFAULT 0 CHECK(active IN (0, 1))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_trip ON trips(user_id) WHERE active = 1;
CREATE INDEX IF NOT EXISTS trips_by_user ON trips(user_id, archived);
CREATE TABLE IF NOT EXISTS allocations (
    trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    amount TEXT NOT NULL,
    PRIMARY KEY (trip_id, category)
);
CREATE TABLE IF NOT EXISTS operations (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    trip_id INTEGER NOT NULL REFERENCES trips(id),
    kind TEXT NOT NULL CHECK(kind IN ('expense', 'topup')),
    category TEXT,
    amount TEXT NOT NULL,
    currency TEXT NOT NULL,
    rate TEXT NOT NULL,
    rate_source TEXT NOT NULL,
    rate_date TEXT,
    budget_amount TEXT NOT NULL,
    operation_date TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    request_id TEXT,
    request_hash TEXT,
    CHECK((kind = 'expense' AND category IS NOT NULL) OR
          (kind = 'topup' AND category IS NULL)),
    UNIQUE(user_id, request_id)
);
CREATE INDEX IF NOT EXISTS operations_by_trip_date ON operations(user_id, trip_id, operation_date);
CREATE INDEX IF NOT EXISTS operations_by_category ON operations(user_id, trip_id, category);
"""


async def initialize(db: aiosqlite.Connection) -> None:
    row = await (await db.execute("PRAGMA user_version")).fetchone()
    version = row[0]
    if version > SCHEMA_VERSION:
        raise RuntimeError("Версия схемы базы данных новее поддерживаемой")
    if version == SCHEMA_VERSION:
        return
    await db.execute("BEGIN IMMEDIATE")
    try:
        if version == 0:
            for statement in SCHEMA.split(";"):
                if statement.strip():
                    await db.execute(statement)
        elif version == 1:
            await db.execute("ALTER TABLE operations ADD COLUMN request_hash TEXT")
        await db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        await db.commit()
    except Exception:
        await db.rollback()
        raise
