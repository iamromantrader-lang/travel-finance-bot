"""Подключение и инициализация SQLite."""

from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite

from .schema import initialize


@asynccontextmanager
async def open_database(path: str | Path):
    db = await aiosqlite.connect(path, isolation_level=None)
    db.row_factory = aiosqlite.Row
    try:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("PRAGMA busy_timeout = 5000")
        await initialize(db)
        yield db
    finally:
        await db.close()
