"""Контракты валютных курсов и транспорт без привязки к формату поставщика."""

import asyncio
from email.utils import parsedate_to_datetime
from datetime import timezone
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Callable, Mapping, Protocol

import httpx


class CurrencyError(Exception):
    """Базовая ошибка недоступных или некорректных валютных данных."""


class CurrencyNetworkError(CurrencyError):
    pass


class CurrencyRateLimitError(CurrencyError):
    def __init__(self, retry_after: float | None = None):
        super().__init__("Превышен лимит запросов")
        self.retry_after = retry_after


class CurrencyServerError(CurrencyError):
    pass


class CurrencyResponseError(CurrencyError):
    pass


class UnsupportedCurrencyError(CurrencyError):
    pass


@dataclass(frozen=True)
class RateSnapshot:
    base: str
    rates: Mapping[str, Decimal]
    as_of: datetime | None = None
    source: str | None = None
    retrieved_at: datetime | None = None
    stale: bool = False


class RateProvider(Protocol):
    async def get_rates(self, base: str) -> RateSnapshot: ...

    async def get_supported_currencies(self) -> frozenset[str]: ...


class StaticRateProvider:
    """Адаптер с фиксированными данными для локальной работы и тестов."""

    def __init__(self, snapshot: RateSnapshot):
        self.snapshot = snapshot

    async def get_rates(self, base: str) -> RateSnapshot:
        if base != self.snapshot.base:
            raise UnsupportedCurrencyError(base)
        from dataclasses import replace
        return replace(self.snapshot, source="тестовый адаптер")

    async def get_supported_currencies(self) -> frozenset[str]:
        return frozenset((self.snapshot.base, *self.snapshot.rates))


class HttpRateProvider:
    """Транспортный адаптер с внедряемым запросом и декодером поставщика."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        request_for_base: Callable[[str], httpx.Request],
        decode_rates: Callable[[httpx.Response], RateSnapshot],
        supported_currencies: frozenset[str],
        timeout: float = 10.0,
    ):
        if timeout <= 0:
            raise ValueError("Тайм-аут должен быть положительным")
        self.client = client
        self.request_for_base = request_for_base
        self.decode_rates = decode_rates
        self.currencies = supported_currencies
        self.timeout = timeout

    async def get_supported_currencies(self) -> frozenset[str]:
        return self.currencies

    async def get_rates(self, base: str) -> RateSnapshot:
        if base not in self.currencies:
            raise UnsupportedCurrencyError(base)
        try:
            async with asyncio.timeout(self.timeout):
                response = await self.client.send(self.request_for_base(base))
        except (httpx.RequestError, TimeoutError) as exc:
            raise CurrencyNetworkError("Запрос курсов не выполнен") from exc
        if response.status_code == 429:
            raw = response.headers.get("Retry-After")
            delay = None
            if raw:
                try:
                    delay = max(0.0, float(raw))
                except ValueError:
                    try:
                        delay = max(0.0, (parsedate_to_datetime(raw) - datetime.now(timezone.utc)).total_seconds())
                    except (TypeError, ValueError, OverflowError):
                        pass
            raise CurrencyRateLimitError(delay)
        if response.status_code >= 500:
            raise CurrencyServerError("Сервис курсов недоступен")
        try:
            response.raise_for_status()
            snapshot = self.decode_rates(response)
        except (httpx.HTTPStatusError, ValueError, TypeError, KeyError) as exc:
            raise CurrencyResponseError("Некорректный ответ сервиса курсов") from exc
        if not isinstance(snapshot, RateSnapshot) or snapshot.base != base:
            raise CurrencyResponseError("Некорректный снимок курсов")
        if not isinstance(snapshot.rates, Mapping):
            raise CurrencyResponseError("Некорректный набор курсов")
        for code, value in snapshot.rates.items():
            if (code not in self.currencies or not isinstance(value, Decimal)
                    or not value.is_finite() or value <= 0):
                raise CurrencyResponseError("Некорректный курс")
        return snapshot

    async def aclose(self) -> None:
        await self.client.aclose()

    async def __aenter__(self) -> "HttpRateProvider":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()
