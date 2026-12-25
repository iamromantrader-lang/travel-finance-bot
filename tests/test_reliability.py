"""Проверки ограничения запросов и конечных повторов."""

import asyncio

import httpx
import pytest

from travel_finance_bot.api.currency import (CurrencyNetworkError, CurrencyRateLimitError,
    CurrencyResponseError, CurrencyServerError, HttpRateProvider, RateSnapshot)
from travel_finance_bot.api.reliability import RequestLimiter, ResilientRateProvider


class Clock:
    def __init__(self):
        self.value = 0.0

    def __call__(self):
        return self.value


@pytest.mark.asyncio
async def test_concurrent_limiter():
    clock = Clock()
    limiter = RequestLimiter(2, 10, clock)
    results = await asyncio.gather(*(limiter.acquire() for _ in range(3)), return_exceptions=True)
    assert sum(item is None for item in results) == 2
    assert isinstance(results[-1], CurrencyRateLimitError)
    assert results[-1].retry_after == 10
    clock.value = 10
    await limiter.acquire()


@pytest.mark.asyncio
async def test_retry_after_and_network_retries():
    clock = Clock()
    statuses = [429, 500, 200]
    delays = []

    async def sleep(delay):
        delays.append(delay)
        clock.value += delay

    def response(request):
        status = statuses.pop(0)
        return httpx.Response(status, headers={"Retry-After": "2"} if status == 429 else {})

    client = httpx.AsyncClient(transport=httpx.MockTransport(response))
    provider = HttpRateProvider(client, lambda base: client.build_request("GET", "https://example.test/"),
                                lambda result: RateSnapshot("USD", {}), frozenset({"USD"}))
    wrapper = ResilientRateProvider(provider, RequestLimiter(1, 1, clock), 2, 0.5, 5, sleep)
    assert (await wrapper.get_rates("USD")).base == "USD"
    assert delays == [2, 1]
    await wrapper.aclose()
    assert client.is_closed


@pytest.mark.asyncio
async def test_no_retry_for_bad_response_and_bounded_network():
    class Provider:
        calls = 0

        async def get_rates(self, base):
            self.calls += 1
            raise CurrencyResponseError("Некорректный ответ")

    provider = Provider()
    wrapper = ResilientRateProvider(provider, RequestLimiter(10, 1), 3, 0.1, 1)
    with pytest.raises(CurrencyResponseError):
        await wrapper.get_rates("USD")
    assert provider.calls == 1

    async def failed(request):
        raise httpx.ConnectError("Нет сети", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(failed))
    http_provider = HttpRateProvider(client, lambda base: client.build_request("GET", "https://example.test/"),
                                     lambda result: RateSnapshot("USD", {}), frozenset({"USD"}))
    delays = []
    async def sleep(delay):
        delays.append(delay)
    retrying = ResilientRateProvider(http_provider, RequestLimiter(10, 1), 2, 0.1, 1, sleep)
    with pytest.raises(CurrencyNetworkError):
        await retrying.get_rates("USD")
    assert delays == [0.1, 0.2]
    await retrying.aclose()
