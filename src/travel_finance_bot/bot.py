"""Запуск Telegram-бота с освобождением сетевых ресурсов."""

import asyncio

from aiogram import Bot

from travel_finance_bot.config import load_settings
from travel_finance_bot.diagnostics import configure_logging
from travel_finance_bot.telegram import create_dispatcher


async def run() -> None:
    settings = load_settings()
    if not settings.bot_token:
        raise ValueError("Для запуска Telegram-бота нужен BOT_TOKEN")
    configure_logging(settings.log_level)
    bot = Bot(settings.bot_token)
    dispatcher = create_dispatcher(settings.database_path, settings=settings)
    try:
        await dispatcher.start_polling(bot)
    finally:
        await dispatcher.storage.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(run())
