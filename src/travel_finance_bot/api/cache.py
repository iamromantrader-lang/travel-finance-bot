"""Асинхронный TTL-кэш валютных данных с ограниченным сроком устаревания."""

import asyncio
import time
from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Callable

from .currency import CurrencyNetworkError, CurrencyRateLimitError, CurrencyServerError, RateProvider, RateSnapshot


@dataclass(frozen=True)
class CacheEntry:
    snapshot: RateSnapshot
    received_at: float


class CachedRateProvider:
    def __init__(self, provider: RateProvider, ttl: float, max_stale: float, max_size: int,
                 clock: Callable[[], float] = time.monotonic,
                 utcnow: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        if ttl <= 0 or max_stale < 0 or max_size < 1:
            raise ValueError("Некорректные параметры валютного кэша")
        self.provider = provider
        self.ttl = ttl
        self.max_stale = max_stale
        self.max_size = max_size
        self.clock = clock
        self.utcnow = utcnow
        self.entries: OrderedDict[str, CacheEntry] = OrderedDict()
        self.lock = asyncio.Lock()

    async def get_supported_currencies(self) -> frozenset[str]:
        return await self.provider.get_supported_currencies()

    def prune(self) -> None:
        now = self.clock()
        for key in list(self.entries):
            if now - self.entries[key].received_at > self.ttl + self.max_stale:
                del self.entries[key]

    async def get_rates(self, base: str) -> RateSnapshot:
        async with self.lock:
            self.prune()
            entry = self.entries.get(base)
            if entry and self.clock() - entry.received_at <= self.ttl:
                self.entries.move_to_end(base)
                return entry.snapshot
            try:
                snapshot = await self.provider.get_rates(base)
            except (CurrencyNetworkError, CurrencyRateLimitError, CurrencyServerError):
                if entry and self.clock() - entry.received_at <= self.ttl + self.max_stale:
                    self.entries.move_to_end(base)
                    return replace(entry.snapshot, stale=True)
                raise
            snapshot = replace(snapshot, retrieved_at=self.utcnow(), stale=False)
            self.entries[base] = CacheEntry(snapshot, self.clock())
            self.entries.move_to_end(base)
            while len(self.entries) > self.max_size:
                self.entries.popitem(last=False)
            return snapshot

    async def aclose(self) -> None:
        close = getattr(self.provider, "aclose", None)
        if close:
            await close()
