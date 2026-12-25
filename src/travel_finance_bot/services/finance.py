"""Сводка финансов поездки на выбранную дату."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Mapping

from travel_finance_bot.services.budget.models import ExpenseCategory
from travel_finance_bot.services.operations import OperationService
from travel_finance_bot.services.trips import TripService


@dataclass(frozen=True)
class FinanceSummary:
    initial_budget: Decimal
    topups: Decimal
    expenses: Decimal
    balance: Decimal
    usage_percent: Decimal | None
    by_category: Mapping[ExpenseCategory, Decimal]
    category_remaining: Mapping[ExpenseCategory, Decimal]
    daily_budget: Decimal
    average_actual_daily: Decimal
    available_daily: Decimal
    overrun: Decimal
    is_over_budget: bool


class FinanceService:
    def __init__(self, trips: TripService, operations: OperationService):
        self.trips = trips
        self.operations = operations

    async def summarize(self, user_id: int, trip_id: int, today: date | None = None) -> FinanceSummary:
        plan = await self.trips.get(user_id, trip_id)
        records = await self.operations.history(user_id, trip_id)
        today = today or date.today()
        precision = max([len(plan.total.as_tuple().digits),
                         *(len(item.budget_amount.as_tuple().digits) for item in records)], default=1)
        with localcontext() as context:
            context.prec = max(50, precision + len(str(len(records) + 1)) + 35)
            return self._calculate(plan, records, today)

    def _calculate(self, plan, records, today: date) -> FinanceSummary:
        topups = sum((item.budget_amount for item in records if item.kind == "topup"), Decimal(0))
        expenses = sum((item.budget_amount for item in records if item.kind == "expense"), Decimal(0))
        by_category = {category: sum((item.budget_amount for item in records
                                      if item.kind == "expense" and item.category == category), Decimal(0))
                       for category in ExpenseCategory}
        balance = plan.total + topups - expenses
        elapsed = max(0, min((today - plan.start_date).days + 1,
                             (plan.end_date - plan.start_date).days + 1))
        remaining_days = max(0, (plan.end_date - max(today, plan.start_date)).days + 1)
        denominator = plan.total + topups
        return FinanceSummary(
                initial_budget=plan.total,
                topups=topups,
                expenses=expenses,
                balance=balance,
                usage_percent=expenses / denominator * 100 if denominator else None,
                by_category=by_category,
                category_remaining={category: limit - by_category[category]
                                    for category, limit in plan.allocations.items()},
                daily_budget=plan.total / ((plan.end_date - plan.start_date).days + 1),
                average_actual_daily=expenses / elapsed if elapsed else Decimal(0),
                available_daily=balance / remaining_days if remaining_days else Decimal(0),
                overrun=max(Decimal(0), -balance),
                is_over_budget=balance < 0,
            )
