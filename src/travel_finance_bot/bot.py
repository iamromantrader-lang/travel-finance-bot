"""Запуск Telegram-бота с освобождением сетевых ресурсов."""

import asyncio

from aiogram import Bot

from travel_finance_bot.config import load_settings
from travel_finance_bot.telegram import create_dispatcher


async def run() -> None:
    settings = load_settings()
    if not settings.bot_token:
        raise ValueError("Для запуска Telegram-бота нужен BOT_TOKEN")
    bot = Bot(settings.bot_token)
    try:
        await create_dispatcher(settings.database_path).start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(run())
