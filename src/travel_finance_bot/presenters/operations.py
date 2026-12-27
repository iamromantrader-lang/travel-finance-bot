"""Подтверждение финансовой операции."""

from datetime import date
from decimal import Decimal

from travel_finance_bot.presenters.dates import format_date
from travel_finance_bot.presenters.finance import format_rate, money, safe
from travel_finance_bot.services.budget.models import CATEGORY_LABELS, ExpenseCategory
from travel_finance_bot.services.operations import OperationQuote


def confirmation_text(data: dict, trip_name: str, quote: OperationQuote) -> str:
    kind = data["kind"]
    category = ExpenseCategory(data["category"]) if data.get("category") else None
    operation_day = date.fromisoformat(data["operation_date"])
    lines = ["<b>🛒 Подтверждение расхода</b>" if kind == "expense" else "<b>💵 Подтверждение пополнения</b>", "",
             f"Путешествие: {safe(trip_name)}"]
    if category:
        lines.append(f"Категория: {safe(CATEGORY_LABELS[category])}")
    lines.extend([f"Дата операции: {format_date(operation_day)}",
                  f"Описание: {safe(data['description']) or 'не указано'}", "",
                  f"Сумма: {money(Decimal(data['amount']), data['currency'])}",
                  f"Курс: 1 {data['currency']} = {format_rate(quote.rate)} {quote.budget_currency}",
                  f"Итого: <b>{money(quote.budget_amount, quote.budget_currency)}</b>",
                  f"Способ определения курса: {'ручной' if quote.source == 'ручной' else '1:1, та же валюта' if quote.source == 'та же валюта' else 'доступный курс'}",
                  f"Источник курса: {safe(quote.source)}",
                  f"Дата курса: {format_date(quote.rate_date) if quote.rate_date else 'не указана (ручной ввод)' if quote.source == 'ручной' else 'не указана'}"])
    if "устаревший курс" in quote.source:
        lines.append("⚠️ Использован устаревший курс из кэша.")
    if quote.source not in ("ручной", "та же валюта") and quote.rate_date != operation_day:
        lines.append("⚠️ Дата операции отличается от даты курса. Исторический или будущий курс не запрашивался.")
    return "\n".join(lines)
