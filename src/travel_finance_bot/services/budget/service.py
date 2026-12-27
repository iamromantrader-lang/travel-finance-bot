"""Расчёт показателей бюджета путешествия."""

from decimal import Decimal, localcontext
from typing import Protocol

from .models import BudgetPlan, BudgetSummary
from .validation import validate_plan


class CurrencyConverter(Protocol):
    async def convert(self, amount: Decimal, source: str, target: str) -> Decimal: ...


class BudgetPlanningService:
    def __init__(self, converter: CurrencyConverter):
        self.converter = converter

    def distribution(self, plan: BudgetPlan) -> tuple[Decimal, Decimal]:
        allocated = sum(plan.allocations.values(), Decimal(0))
        return allocated, plan.total - allocated - plan.reserve

    def max_allocation(self, plan: BudgetPlan, field: str) -> Decimal:
        if field == "reserve":
            return plan.total - sum(plan.allocations.values(), Decimal(0))
        return plan.total - plan.reserve - sum(
            (value for category, value in plan.allocations.items() if category.value != field), Decimal(0))

    async def summarize(self, plan: BudgetPlan) -> BudgetSummary:
        validate_plan(plan)
        days = (plan.end_date - plan.start_date).days + 1
        destination_total = await self.converter.convert(
            plan.total, plan.currency, plan.destination_currency
        )
        with localcontext() as context:
            values = [plan.total, plan.reserve, *plan.allocations.values()]
            context.prec = max(50, max(len(value.as_tuple().digits) for value in values)
                               + len(str(len(values))) + 35)
            allocated = sum(plan.allocations.values(), Decimal(0))
            return BudgetSummary(
                duration_days=days,
                daily_budget=plan.total / days,
                per_person_budget=plan.total / plan.travelers,
                daily_per_person_budget=plan.total / (days * plan.travelers),
                allocated=allocated,
                reserve=plan.reserve,
                unallocated=plan.total - allocated - plan.reserve,
                destination_total=destination_total,
                destination_currency=plan.destination_currency,
            )
