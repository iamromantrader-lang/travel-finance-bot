"""Локальная проверка инфраструктуры без запуска Telegram."""

import asyncio

import aiosqlite
from aiogram import Dispatcher
from httpx import AsyncClient

from .config import load_settings


async def main() -> None:
    load_settings()
    Dispatcher()
    async with AsyncClient(), aiosqlite.connect(":memory:") as db:
        await db.execute_fetchall("SELECT 1")
    print("Конфигурация и зависимости проверены. Telegram не запущен.")


if __name__ == "__main__":
    asyncio.run(main())
