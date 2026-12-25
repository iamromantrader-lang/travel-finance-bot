"""Ограничение чатов и частоты пользовательских Update."""

import asyncio
import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update


class UserGuardMiddleware(BaseMiddleware):
    def __init__(self, limit: int, period: float, clock: Callable[[], float] = time.monotonic):
        if limit < 1 or period <= 0:
            raise ValueError("Некорректный лимит пользовательских запросов")
        self.limit = limit
        self.period = period
        self.clock = clock
        self.calls: dict[int, deque[float]] = defaultdict(deque)
        self.lock = asyncio.Lock()

    async def __call__(self, handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
                       event: Update, data: dict[str, Any]) -> Any:
        message = event.message
        callback = event.callback_query
        chat = message.chat if message else getattr(getattr(callback, "message", None), "chat", None)
        if chat is None or chat.type != "private":
            if callback:
                await callback.answer("Финансовые команды доступны только в личном чате.", show_alert=True)
            return None
        user = message.from_user if message else callback.from_user
        if user is None:
            return None
        async with self.lock:
            now = self.clock()
            calls = self.calls[user.id]
            while calls and now - calls[0] >= self.period:
                calls.popleft()
            if len(calls) >= self.limit:
                blocked = True
            else:
                calls.append(now)
                blocked = False
            for user_id in list(self.calls):
                if user_id != user.id and self.calls[user_id] and now - self.calls[user_id][-1] >= self.period:
                    del self.calls[user_id]
        if blocked:
            if callback:
                await callback.answer("Слишком много запросов. Повторите позже.", show_alert=True)
            else:
                await message.answer("Слишком много запросов. Повторите позже.")
            return None
        return await handler(event, data)
