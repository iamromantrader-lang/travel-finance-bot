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

    async def summarize(self, plan: BudgetPlan) -> BudgetSummary:
        validate_plan(plan)
        days = (plan.end_date - plan.start_date).days + 1
        allocated = sum(plan.allocations.values(), Decimal(0))
        destination_total = await self.converter.convert(
            plan.total, plan.currency, plan.destination_currency
        )
        with localcontext() as context:
            context.prec = max(50, len(plan.total.as_tuple().digits) + 35)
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
