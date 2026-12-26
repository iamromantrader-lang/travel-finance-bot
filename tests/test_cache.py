"""Проверки TTL-кэша с управляемым временем."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from travel_finance_bot.api.cache import CachedRateProvider
from travel_finance_bot.api.currency import CurrencyNetworkError, RateSnapshot


class Clock:
    def __init__(self):
        self.value = 0.0

    def __call__(self):
        return self.value


class Provider:
    def __init__(self):
        self.calls = []
        self.fail = False

    async def get_rates(self, base):
        self.calls.append(base)
        await asyncio.sleep(0)
        if self.fail:
            raise CurrencyNetworkError("Сеть недоступна")
        return RateSnapshot(base, {"EUR": Decimal("0.8")},
                            datetime(2026, 1, 1, tzinfo=timezone.utc), "поставщик")

    async def get_supported_currencies(self):
        return frozenset({"USD", "EUR"})


@pytest.mark.asyncio
async def test_hit_expiry_and_stale():
    clock = Clock()
    provider = Provider()
    cache = CachedRateProvider(provider, 10, 20, 2, clock)
    first = await cache.get_rates("USD")
    assert first.retrieved_at and first.as_of.year == 2026
    assert await cache.get_rates("USD") == first
    assert provider.calls == ["USD"]
    clock.value = 11
    provider.fail = True
    stale = await cache.get_rates("USD")
    assert stale.stale and stale.as_of == first.as_of
    clock.value = 31
    with pytest.raises(CurrencyNetworkError):
        await cache.get_rates("USD")
    provider.fail = False
    assert not (await cache.get_rates("USD")).stale
    assert provider.calls == ["USD", "USD", "USD", "USD"]


@pytest.mark.asyncio
async def test_size_and_concurrent_fetch():
    clock = Clock()
    provider = Provider()
    cache = CachedRateProvider(provider, 10, 0, 1, clock)
    results = await asyncio.gather(*(cache.get_rates("USD") for _ in range(10)))
    assert all(item == results[0] for item in results)
    assert provider.calls == ["USD"]
    await cache.get_rates("EUR")
    assert list(cache.entries) == ["EUR"]
    await cache.get_rates("USD")
    assert provider.calls == ["USD", "EUR", "USD"]


@pytest.mark.asyncio
async def test_close_provider():
    class ClosableProvider(Provider):
        closed = False

        async def aclose(self):
            self.closed = True

    provider = ClosableProvider()
    cache = CachedRateProvider(provider, 10, 0, 1)
    await cache.aclose()
    assert provider.closed


@pytest.mark.asyncio
async def test_stale_warning_to_user():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from travel_finance_bot.handlers.currency import rates
    from travel_finance_bot.services.converter import ConversionService

    clock = Clock()
    provider = Provider()
    cache = CachedRateProvider(provider, 1, 10, 2, clock)
    await cache.get_rates("USD")
    clock.value = 2
    provider.fail = True

    class Message:
        answer = AsyncMock()
        from_user = SimpleNamespace(id=1)

    state = SimpleNamespace(clear=AsyncMock())
    trips = SimpleNamespace(preferred_currency=AsyncMock(return_value=None))
    await rates(Message(), state, cache, ConversionService(cache, "USD"), trips)
    state.clear.assert_awaited_once()
    text = Message.answer.await_args.args[0]
    assert "устаревший курс" in text
    assert "01.01.2026" in text
