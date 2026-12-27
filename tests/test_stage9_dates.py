"""Проверки единого пользовательского формата дат и денежных сумм."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from travel_finance_bot.presenters.dates import format_date, format_timestamp, parse_date
from travel_finance_bot.presenters.finance import format_percent, format_rate, money


@pytest.mark.parametrize("value,expected", [
    ("29.02.2028", date(2028, 2, 29)),
    ("2028-02-29", date(2028, 2, 29)),
    ("01.01.2027", date(2027, 1, 1)),
])
def test_date_input_and_display(value, expected):
    assert parse_date(value) == expected
    assert format_date(expected) == expected.strftime("%d.%m.%Y")


@pytest.mark.parametrize("value", [
    "29.02.2027", "31.04.2027", "2027-02-29", "1.1.2027", "2027/01/01", "",
])
def test_invalid_dates_are_rejected(value):
    with pytest.raises(ValueError):
        parse_date(value)


def test_money_uses_currency_precision_and_russian_separator():
    assert money(Decimal("1200.50"), "USD") == "1 200,50 USD"
    assert money(Decimal("1200.51"), "JPY") == "1 201 JPY"


@pytest.mark.parametrize("value,expected", [
    ("82.001150", "82,00"), ("1.07258391", "1,07"),
    ("1234.5", "1 234,50"), ("0.01219567", "0,0122"),
    ("0.000123456", "0,000123"), ("0.0000123456789000", "0,0000123"),
    ("0.9999", "1,00"), ("0.00000000000000000001", "1E-20"),
])
def test_rate_display_uses_adaptive_precision(value, expected):
    assert format_rate(Decimal(value)) == expected


@pytest.mark.parametrize("value", ["0", "-0.1", "NaN", "Infinity"])
def test_rate_display_rejects_nonpositive_or_nonfinite_values(value):
    with pytest.raises(ValueError):
        format_rate(Decimal(value))


def test_percent_uses_one_decimal_and_russian_separator():
    assert format_percent(Decimal("11.093")) == "11,1%"
    assert format_percent(Decimal("1234.56")) == "1 234,6%"


def test_timestamp_declares_timezone():
    source = datetime(2026, 12, 26, 18, 48, tzinfo=timezone(timedelta(hours=3)))
    assert format_timestamp(source) == "26.12.2026, 15:48 UTC"
    assert "пояс не указан" in format_timestamp(source.replace(tzinfo=None))
