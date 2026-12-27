"""Проверка входных данных плана путешествия."""

from datetime import date
from decimal import Decimal, localcontext

from travel_finance_bot.services.converter import currency_code

from .models import BudgetPlan, ExpenseCategory


def valid_money(value: Decimal, label: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
        raise ValueError(f"{label}: требуется неотрицательное конечное значение Decimal")


def validate_plan(plan: BudgetPlan) -> None:
    if not isinstance(plan.name, str) or not plan.name.strip():
        raise ValueError("Укажите название путешествия")
    if not isinstance(plan.destination_country, str) or not plan.destination_country.strip():
        raise ValueError("Укажите страну назначения")
    if not isinstance(plan.start_date, date) or not isinstance(plan.end_date, date):
        raise ValueError("Укажите корректные даты")
    if plan.end_date < plan.start_date:
        raise ValueError("Дата окончания раньше даты начала")
    if isinstance(plan.travelers, bool) or not isinstance(plan.travelers, int) or plan.travelers <= 0:
        raise ValueError("Количество путешественников должно быть положительным")
    currency_code(plan.currency)
    currency_code(plan.destination_currency)
    valid_money(plan.total, "Общий бюджет")
    valid_money(plan.reserve, "Резерв")
    for category, amount in plan.allocations.items():
        if not isinstance(category, ExpenseCategory):
            raise ValueError("Неизвестная категория расходов")
        valid_money(amount, category.value)
    values = [plan.total, plan.reserve, *plan.allocations.values()]
    with localcontext() as context:
        context.prec = max(50, max(len(value.as_tuple().digits) for value in values)
                           + len(str(len(values))) + 35)
        if sum(plan.allocations.values(), Decimal(0)) + plan.reserve > plan.total:
            raise ValueError("Распределение и резерв превышают общий бюджет")
