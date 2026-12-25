"""Currency rate contracts and transport independent of a provider response format."""

import asyncio
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Callable, Mapping, Protocol

import httpx


class CurrencyError(Exception):
    """Base error for unavailable or invalid currency data."""


class CurrencyNetworkError(CurrencyError):
    pass


class CurrencyRateLimitError(CurrencyError):
    pass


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


class RateProvider(Protocol):
    async def get_rates(self, base: str) -> RateSnapshot: ...

    async def get_supported_currencies(self) -> frozenset[str]: ...


class StaticRateProvider:
    """Deterministic adapter for offline use and tests."""

    def __init__(self, snapshot: RateSnapshot):
        self.snapshot = snapshot

    async def get_rates(self, base: str) -> RateSnapshot:
        if base != self.snapshot.base:
            raise UnsupportedCurrencyError(base)
        return self.snapshot

    async def get_supported_currencies(self) -> frozenset[str]:
        return frozenset((self.snapshot.base, *self.snapshot.rates))


class HttpRateProvider:
    """Transport adapter configured with a provider-specific request and decoder."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        request_for_base: Callable[[str], httpx.Request],
        decode_rates: Callable[[httpx.Response], RateSnapshot],
        supported_currencies: frozenset[str],
        timeout: float = 10.0,
    ):
        if timeout <= 0:
            raise ValueError("timeout must be positive")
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
            raise CurrencyNetworkError("Currency request failed") from exc
        if response.status_code == 429:
            raise CurrencyRateLimitError("Rate limit reached")
        if response.status_code >= 500:
            raise CurrencyServerError("Currency service unavailable")
        try:
            response.raise_for_status()
            snapshot = self.decode_rates(response)
        except (httpx.HTTPStatusError, ValueError, TypeError, KeyError) as exc:
            raise CurrencyResponseError("Invalid currency response") from exc
        if not isinstance(snapshot, RateSnapshot) or snapshot.base != base:
            raise CurrencyResponseError("Invalid currency snapshot")
        if not isinstance(snapshot.rates, Mapping):
            raise CurrencyResponseError("Invalid rates mapping")
        for code, value in snapshot.rates.items():
            if (code not in self.currencies or not isinstance(value, Decimal)
                    or not value.is_finite() or value <= 0):
                raise CurrencyResponseError("Invalid rate")
        return snapshot

    async def aclose(self) -> None:
        await self.client.aclose()

    async def __aenter__(self) -> "HttpRateProvider":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()
