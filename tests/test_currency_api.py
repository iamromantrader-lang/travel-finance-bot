import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import httpx
import pytest

from travel_finance_bot.api.currency import (
    CurrencyNetworkError, CurrencyRateLimitError, CurrencyResponseError,
    CurrencyServerError, HttpRateProvider, RateSnapshot, StaticRateProvider,
    UnsupportedCurrencyError,
)


async def test_static_provider():
    stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
    provider = StaticRateProvider(RateSnapshot("USD", {"EUR": Decimal("0.8")}, stamp))
    assert await provider.get_supported_currencies() == frozenset({"USD", "EUR"})
    assert (await provider.get_rates("USD")).as_of == stamp
    with pytest.raises(UnsupportedCurrencyError):
        await provider.get_rates("JPY")


def make_provider(handler, decoder=lambda response: RateSnapshot("USD", {"EUR": Decimal("0.8")})):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return HttpRateProvider(client, lambda base: client.build_request("GET", "https://example.test/rates"), decoder, frozenset({"USD", "EUR"}), timeout=0.5)


async def test_http_success_and_close():
    provider = make_provider(lambda request: httpx.Response(200, json={"ignored": True}))
    async with provider:
        assert (await provider.get_rates("USD")).rates["EUR"] == Decimal("0.8")
        assert await provider.get_supported_currencies() == frozenset({"USD", "EUR"})
    assert provider.client.is_closed


@pytest.mark.parametrize("status,error", [(429, CurrencyRateLimitError), (500, CurrencyServerError), (503, CurrencyServerError), (400, CurrencyResponseError)])
async def test_http_status(status, error):
    async with make_provider(lambda request: httpx.Response(status)) as provider:
        with pytest.raises(error):
            await provider.get_rates("USD")


async def test_network_error():
    def failure(request):
        raise httpx.ConnectError("offline", request=request)
    async with make_provider(failure) as provider:
        with pytest.raises(CurrencyNetworkError):
            await provider.get_rates("USD")


async def test_bad_response():
    async with make_provider(lambda request: httpx.Response(200), lambda response: None) as provider:
        with pytest.raises(CurrencyResponseError):
            await provider.get_rates("USD")


async def test_unsupported_before_request():
    def unexpected(request):
        raise AssertionError("No request expected")
    async with make_provider(unexpected) as provider:
        with pytest.raises(UnsupportedCurrencyError):
            await provider.get_rates("JPY")


@pytest.mark.parametrize("rates", [{"EUR": Decimal(0)}, {"EUR": Decimal("NaN")}, {"EUR": "0.8"}, {"ZZZ": Decimal(1)}])
async def test_invalid_snapshot_rates(rates):
    async with make_provider(lambda request: httpx.Response(200), lambda response: RateSnapshot("USD", rates)) as provider:
        with pytest.raises(CurrencyResponseError):
            await provider.get_rates("USD")


async def test_timeout():
    async def slow(request):
        await asyncio.sleep(0.1)
        return httpx.Response(200)
    provider = make_provider(slow)
    provider.timeout = 0.001
    async with provider:
        with pytest.raises(CurrencyNetworkError):
            await provider.get_rates("USD")
