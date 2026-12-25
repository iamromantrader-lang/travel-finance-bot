"""Ограничение частоты и конечные повторы временных ошибок поставщика."""

import asyncio
import time
from collections import deque
from typing import Awaitable, Callable

from .currency import CurrencyNetworkError, CurrencyRateLimitError, CurrencyServerError, RateProvider, RateSnapshot


class RequestLimiter:
    def __init__(self, limit: int, period: float, clock: Callable[[], float] = time.monotonic):
        if limit < 1 or period <= 0:
            raise ValueError("Некорректный лимит запросов")
        self.limit = limit
        self.period = period
        self.clock = clock
        self.calls: deque[float] = deque()
        self.lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self.lock:
            now = self.clock()
            while self.calls and now - self.calls[0] >= self.period:
                self.calls.popleft()
            if len(self.calls) >= self.limit:
                raise CurrencyRateLimitError(max(0.0, self.period - (now - self.calls[0])))
            self.calls.append(now)


class ResilientRateProvider:
    def __init__(self, provider: RateProvider, limiter: RequestLimiter, retries: int,
                 backoff: float, max_delay: float,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep):
        if retries < 0 or backoff <= 0 or max_delay <= 0:
            raise ValueError("Некорректные параметры повторных запросов")
        self.provider = provider
        self.limiter = limiter
        self.retries = retries
        self.backoff = backoff
        self.max_delay = max_delay
        self.sleep = sleep

    async def get_supported_currencies(self) -> frozenset[str]:
        return await self.provider.get_supported_currencies()

    async def get_rates(self, base: str) -> RateSnapshot:
        for attempt in range(self.retries + 1):
            try:
                await self.limiter.acquire()
                return await self.provider.get_rates(base)
            except (CurrencyRateLimitError, CurrencyNetworkError, CurrencyServerError) as exc:
                if attempt >= self.retries:
                    raise
                delay = min(self.max_delay, self.backoff * 2 ** attempt)
                if isinstance(exc, CurrencyRateLimitError) and exc.retry_after is not None:
                    if exc.retry_after > self.max_delay:
                        raise
                    delay = max(delay, exc.retry_after)
                await self.sleep(delay)
        raise RuntimeError("Исчерпаны попытки получения курсов")

    async def aclose(self) -> None:
        close = getattr(self.provider, "aclose", None)
        if close:
            await close()
