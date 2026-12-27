"""Проверки защиты чатов, конфигурации и технических журналов."""

import asyncio
from datetime import datetime
from unittest.mock import AsyncMock

import pytest
from aiogram.types import Chat, ErrorEvent, Message, Update, User

from travel_finance_bot.config import load_settings
from travel_finance_bot.diagnostics import configure_logging, handle_error, logger
from travel_finance_bot.middlewares.guard import UserGuardMiddleware


@pytest.mark.asyncio
async def test_private_guard_and_spam():
    user = User(id=3, is_bot=False, first_name="Тест")
    private = Chat(id=3, type="private")
    group = Chat(id=-5, type="group")
    calls = []

    async def handler(event, data):
        calls.append(event.update_id)

    guard = UserGuardMiddleware(1, 60, lambda: 0.0)
    with pytest.MonkeyPatch.context() as patch:
        answer = AsyncMock()
        patch.setattr(Message, "answer", answer)
        for number, chat in ((1, group), (2, private), (3, private)):
            message = Message(message_id=number, date=datetime.now(), chat=chat,
                              from_user=user, text="/budget")
            await guard(handler, Update(update_id=number, message=message), {})
        assert calls == [2]
        assert answer.await_count == 1


def test_configuration_and_safe_log(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("CACHE_TTL=0\n")
    with pytest.raises(ValueError):
        load_settings(env_file)
    env_file.write_text("API_RATE_LIMIT=2\n")
    with pytest.raises(ValueError):
        load_settings(env_file)
    env_file.write_text("LOG_LEVEL=TRACE\n")
    with pytest.raises(ValueError):
        load_settings(env_file)


@pytest.mark.asyncio
async def test_error_log_omits_exception_text(tmp_path):
    configure_logging("DEBUG", str(tmp_path / "logs"))
    try:
        raise RuntimeError("секретное-значение")
    except RuntimeError as error:
        event = ErrorEvent(update=Update(update_id=999), exception=error)
        await handle_error(event)
    for handler in logger.handlers:
        handler.flush()
    content = (tmp_path / "logs" / "bot.log").read_text()
    assert "RuntimeError" in content
    assert "секретное-значение" not in content
