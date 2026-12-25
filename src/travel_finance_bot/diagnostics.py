"""Безопасная диагностика без значений пользовательских данных и секретов."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from traceback import extract_tb

import aiosqlite
from aiogram.types import ErrorEvent

from travel_finance_bot.api.currency import CurrencyError, UnsupportedCurrencyError

logger = logging.getLogger("travel_finance_bot")


def configure_logging(level: str, directory: str = ".logs") -> None:
    Path(directory).mkdir(parents=True, exist_ok=True)
    logger.setLevel(level)
    logger.propagate = False
    if not logger.handlers:
        handler = RotatingFileHandler(Path(directory) / "bot.log", maxBytes=1_000_000,
                                      backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
    logging.getLogger("aiogram").setLevel(logging.CRITICAL)
    logging.getLogger("httpx").setLevel(logging.CRITICAL)


async def handle_error(event: ErrorEvent) -> bool:
    error = event.exception
    trace = extract_tb(error.__traceback__)
    location = trace[-1] if trace else None
    if isinstance(error, UnsupportedCurrencyError):
        message_text = "Валюта не поддерживается."
    elif isinstance(error, CurrencyError):
        message_text = "Валютный сервис временно недоступен."
    elif isinstance(error, aiosqlite.OperationalError):
        message_text = "База данных временно занята. Повторите позже."
    elif isinstance(error, (ValueError, LookupError)):
        message_text = "Проверьте введённые данные или выберите доступную запись."
    else:
        message_text = "Не удалось обработать запрос. Повторите позже."
    logger.log(logging.WARNING if isinstance(error, (CurrencyError, ValueError, LookupError,
        aiosqlite.OperationalError)) else logging.ERROR,
        "Ошибка %s в %s:%s", type(error).__name__,
        location.name if location else "неизвестно", location.lineno if location else 0)
    update = event.update
    message = update.message
    callback = update.callback_query
    chat = message.chat if message else getattr(getattr(callback, "message", None), "chat", None)
    if chat and chat.type == "private":
        if callback:
            await callback.answer(message_text, show_alert=True)
        elif message:
            await message.answer(message_text)
    return True
