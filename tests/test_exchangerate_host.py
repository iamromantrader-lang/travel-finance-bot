"""Проверки контракта exchangerate.host без сетевых запросов."""

from datetime import datetime, timezone
from decimal import Decimal

import httpx
import pytest

from travel_finance_bot.api.currency import CurrencyRateLimitError, CurrencyResponseError, UnsupportedCurrencyError
from travel_finance_bot.api.exchangerate_host import ExchangeRateHostProvider, SUPPORTED_CURRENCIES
from travel_finance_bot.services.converter import ConversionService


def payload(**changes):
    result = {"success": True, "source": "USD", "timestamp": 1766620800,
              "quotes": {"USD" + code: "2" for code in SUPPORTED_CURRENCIES - {"USD"}}}
    result.update(changes)
    return result


@pytest.mark.parametrize("body,error", [
    ({"success": False, "error": {"code": 101}}, CurrencyResponseError),
    ({"success": False, "error": {"code": 104}}, CurrencyRateLimitError),
    ({"success": False, "error": {"code": 105}}, CurrencyResponseError),
    ("broken", CurrencyResponseError),
    (payload(quotes={}), CurrencyResponseError),
])
async def test_provider_errors(body, error):
    calls = []

    def handle(request):
        calls.append(request)
        if body == "broken":
            return httpx.Response(200, content=b"{")
        return httpx.Response(200, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        provider = ExchangeRateHostProvider(client, "secret")
        with pytest.raises(error) as caught:
            await provider.get_rates("USD")
        assert len(calls) == 1
        assert "secret" not in str(caught.value)
        if isinstance(caught.value, CurrencyRateLimitError):
            assert caught.value.retry_after == float("inf")


async def test_one_response_all_currencies_and_cross_rates():
    calls = []

    def handle(request):
        calls.append(request)
        assert request.url.path == "/live"
        assert request.url.params["access_key"] == "secret"
        return httpx.Response(200, json=payload(quotes={
            **{"USD" + code: 2 for code in SUPPORTED_CURRENCIES - {"USD", "EUR", "JPY"}},
            "USDEUR": 0.8, "USDJPY": 120,
        }))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        provider = ExchangeRateHostProvider(client, "secret")
        service = ConversionService(provider, "USD")
        assert await provider.get_supported_currencies() == SUPPORTED_CURRENCIES
        snapshot = await provider.get_rates("USD")
        assert snapshot.as_of == datetime.fromtimestamp(1766620800, timezone.utc)
        assert snapshot.rates["EUR"] == Decimal("0.8")
        assert service.convert_snapshot(Decimal("10"), "USD", "EUR", snapshot) == Decimal("8.00")
        assert service.convert_snapshot(Decimal("8"), "EUR", "USD", snapshot) == Decimal("10.00")
        assert service.convert_snapshot(Decimal("8"), "EUR", "JPY", snapshot) == Decimal("1200")
        assert len(calls) == 1
        with pytest.raises(UnsupportedCurrencyError):
            await provider.get_rates("EUR")
        assert len(calls) == 1


async def test_decimal_precision_and_http_failure():
    def handle(request):
        return httpx.Response(200, content=(
            '{"success":true,"source":"USD","timestamp":1766620800,"quotes":{'
            + ",".join(f'"USD{code}":0.12345678901234567890123456789'
                       for code in SUPPORTED_CURRENCIES - {"USD"}) + "}}"
        ).encode())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        snapshot = await ExchangeRateHostProvider(client, "secret").get_rates("USD")
        assert snapshot.rates["EUR"] == Decimal("0.12345678901234567890123456789")

    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(401))) as client:
        with pytest.raises(CurrencyResponseError) as caught:
            await ExchangeRateHostProvider(client, "secret").get_rates("USD")
        assert "secret" not in str(caught.value)
