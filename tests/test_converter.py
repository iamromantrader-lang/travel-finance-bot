from decimal import Decimal

import pytest

from travel_finance_bot.api.currency import RateSnapshot, StaticRateProvider, UnsupportedCurrencyError, CurrencyResponseError
from travel_finance_bot.services.converter import ConversionService


@pytest.fixture
def converter():
    return ConversionService(StaticRateProvider(RateSnapshot("USD", {"EUR": Decimal("0.8"), "JPY": Decimal("120")})), "USD")


@pytest.mark.parametrize("amount,source,target,expected", [
    ("10", "USD", "EUR", "8.00"),
    ("8", "EUR", "USD", "10.00"),
    ("8", "EUR", "JPY", "1200"),
    ("0.1", "USD", "EUR", "0.08"),
    ("0", "USD", "USD", "0.00"),
    ("12345678901234567890.12", "USD", "EUR", "9876543120987654312.10"),
])
async def test_conversion(converter, amount, source, target, expected):
    assert await converter.convert(Decimal(amount), source, target) == Decimal(expected)


@pytest.mark.parametrize("amount", [Decimal("-1"), Decimal("NaN"), Decimal("Infinity"), 1.2])
async def test_invalid_amount(converter, amount):
    with pytest.raises(ValueError):
        await converter.convert(amount, "USD", "EUR")


async def test_unsupported(converter):
    with pytest.raises(UnsupportedCurrencyError):
        await converter.convert(Decimal(1), "USD", "ZZZ")


@pytest.mark.parametrize("rate", [None, Decimal(0), Decimal("NaN"), Decimal("-1"), "1.2"])
async def test_invalid_rate(rate):
    provider = StaticRateProvider(RateSnapshot("USD", {"EUR": rate}))
    with pytest.raises(CurrencyResponseError):
        await ConversionService(provider, "USD").convert(Decimal(1), "USD", "EUR")


async def test_decimal_precision(converter):
    assert await converter.convert(Decimal("0.03"), "EUR", "USD") == Decimal("0.04")
