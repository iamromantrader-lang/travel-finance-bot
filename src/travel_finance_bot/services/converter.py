"""Конвертация валют без зависимости от HTTP и Telegram."""

from decimal import Decimal, InvalidOperation, localcontext

from travel_finance_bot.api.currency import (
    CurrencyResponseError,
    RateProvider,
    UnsupportedCurrencyError,
)


CURRENCY_MINOR_UNITS = {"JPY": 0, "KRW": 0, "KWD": 3, "BHD": 3}


def currency_code(value: str) -> str:
    if not isinstance(value, str) or len(value) != 3 or not value.isascii() or not value.isalpha():
        raise ValueError("Некорректный код валюты")
    return value.upper()


class ConversionService:
    def __init__(self, provider: RateProvider, base: str):
        self.provider = provider
        self.base = currency_code(base)

    async def convert(self, amount: Decimal, source: str, target: str) -> Decimal:
        if not isinstance(amount, Decimal) or not amount.is_finite() or amount < 0:
            raise ValueError("Сумма должна быть неотрицательным конечным Decimal")
        source, target = currency_code(source), currency_code(target)
        supported = await self.provider.get_supported_currencies()
        if source not in supported:
            raise UnsupportedCurrencyError(source)
        if target not in supported:
            raise UnsupportedCurrencyError(target)
        snapshot = await self.provider.get_rates(self.base)
        if snapshot.base != self.base:
            raise CurrencyResponseError("Неожиданная базовая валюта")

        def rate(code: str) -> Decimal:
            value = Decimal(1) if code == self.base else snapshot.rates.get(code)
            if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
                raise CurrencyResponseError(f"Некорректный или отсутствующий курс для {code}")
            return value

        source_rate, target_rate = rate(source), rate(target)
        units = CURRENCY_MINOR_UNITS.get(target, 2)
        quantum = Decimal(1).scaleb(-units)
        try:
            with localcontext() as context:
                context.prec = max(50, len(amount.as_tuple().digits) + 35)
                result = amount * target_rate / source_rate
                return result.quantize(quantum)
        except InvalidOperation as exc:
            raise ValueError("Сумма превышает поддерживаемую точность") from exc
