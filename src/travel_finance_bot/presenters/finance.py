"""Безопасное форматирование сумм и финансовых показателей."""

from decimal import Decimal, localcontext
from html import escape

from travel_finance_bot.services.budget.models import CATEGORY_LABELS
from travel_finance_bot.services.converter import CURRENCY_MINOR_UNITS


def money(amount: Decimal, currency: str) -> str:
    units = CURRENCY_MINOR_UNITS.get(currency, 2)
    with localcontext() as context:
        context.prec = max(50, len(amount.as_tuple().digits) + 10)
        rounded = amount.quantize(Decimal(1).scaleb(-units))
    value = f"{rounded:,.{units}f}".replace(",", " ").replace(".", ",")
    return f"{value} {escape(currency)}"


def format_rate(rate: Decimal) -> str:
    if not rate.is_finite() or rate <= 0:
        raise ValueError("Некорректный валютный курс")
    if rate.adjusted() < -12 or rate.adjusted() > 20:
        mantissa, exponent = format(rate.normalize(), ".5E").split("E")
        return f"{mantissa.rstrip('0').rstrip('.').replace('.', ',')}E{int(exponent)}"
    with localcontext() as context:
        context.prec = max(50, len(rate.as_tuple().digits) + 10)
        places = max(4, -rate.adjusted() + 4)
        rounded = rate.quantize(Decimal(1).scaleb(-places))
    return format(rounded.normalize(), "f").replace(".", ",")


def safe(value: str) -> str:
    return escape(value, quote=True)


def summary_text(summary, currency: str) -> str:
    lines = ["<b>📊 Статистика поездки</b>", "",
             f"Начальный бюджет: {money(summary.initial_budget, currency)}",
             f"Пополнения: {money(summary.topups, currency)}",
             f"Всего доступно: <b>{money(summary.initial_budget + summary.topups, currency)}</b>",
             "",
             f"Общие расходы: {money(summary.expenses, currency)}",
             f"Остаток: <b>{money(summary.balance, currency)}</b>",
             f"Использовано: {summary.usage_percent:.1f}%" if summary.usage_percent is not None
             else "Использовано: не определяется",
             "",
             f"Начальный дневной бюджет: {money(summary.daily_budget, currency)}",
             f"Средний фактический расход: {money(summary.average_actual_daily, currency)}",
             f"Доступный дневной бюджет: {money(summary.available_daily, currency)}",
             f"Перерасход: {money(summary.overrun, currency)}",
             "Средний фактический расход: все операции, делённые на прошедшие дни поездки.",
             "Будущие операции включены в общие расходы.",
             "",
             "<b>Расходы по категориям</b>:"]
    lines.extend(f"{safe(CATEGORY_LABELS[category])}: {money(value, currency)}"
                 for category, value in summary.by_category.items() if value)
    return "\n".join(lines)
