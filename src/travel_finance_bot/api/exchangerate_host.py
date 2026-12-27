"""Адаптер бесплатного тарифа exchangerate.host с базовой валютой USD."""

import json
from datetime import datetime, timezone
from decimal import Decimal

import httpx

from .currency import (
    CurrencyRateLimitError, CurrencyResponseError, HttpRateProvider,
    RateSnapshot, UnsupportedCurrencyError,
)


SUPPORTED_CURRENCIES = frozenset({"RUB", "USD", "EUR", "CNY", "TRY", "AED", "THB", "GBP", "JPY"})


def decode_live(response: httpx.Response) -> RateSnapshot:
    try:
        data = json.loads(response.content, parse_float=Decimal)
    except (ValueError, UnicodeDecodeError) as exc:
        raise CurrencyResponseError("Некорректный JSON валютного сервиса") from exc
    if not isinstance(data, dict):
        raise CurrencyResponseError("Некорректный ответ валютного сервиса")
    if data.get("success") is False:
        error = data.get("error")
        code = error.get("code") if isinstance(error, dict) else None
        if code == 104:
            raise CurrencyRateLimitError(float("inf"))
        raise CurrencyResponseError("Валютный сервис отклонил запрос")
    if data.get("success") is not True or data.get("source") != "USD":
        raise CurrencyResponseError("Некорректная базовая валюта")
    quotes = data.get("quotes")
    timestamp = data.get("timestamp")
    if not isinstance(quotes, dict) or type(timestamp) is not int:
        raise CurrencyResponseError("Отсутствуют курсы или дата")
    try:
        as_of = datetime.fromtimestamp(timestamp, timezone.utc)
        rates = {code: quotes["USD" + code] for code in SUPPORTED_CURRENCIES - {"USD"}}
    except (KeyError, OverflowError, OSError, ValueError) as exc:
        raise CurrencyResponseError("Отсутствует валюта или дата курса") from exc
    if any(not isinstance(rate, (int, Decimal)) or isinstance(rate, bool) for rate in rates.values()):
        raise CurrencyResponseError("Некорректный тип валютного курса")
    return RateSnapshot("USD", {code: Decimal(rate) for code, rate in rates.items()},
                        as_of=as_of, source="exchangerate.host")


class ExchangeRateHostProvider(HttpRateProvider):
    def __init__(self, client: httpx.AsyncClient, api_key: str, timeout: float = 10.0):
        if not api_key:
            raise ValueError("Для валютного API нужен RATES_API_KEY")
        super().__init__(client,
            lambda base: client.build_request("GET", "https://api.exchangerate.host/live",
                                              params={"access_key": api_key}),
            decode_live, SUPPORTED_CURRENCIES, timeout)

    async def get_rates(self, base: str) -> RateSnapshot:
        if base != "USD":
            raise UnsupportedCurrencyError(base)
        return await super().get_rates(base)
