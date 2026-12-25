"""Контрольные финансовые примеры с заранее известными результатами."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from travel_finance_bot.api.currency import RateSnapshot, StaticRateProvider
from travel_finance_bot.db.connection import open_database
from travel_finance_bot.services.budget import BudgetPlan, BudgetPlanningService, ExpenseCategory
from travel_finance_bot.services.converter import ConversionService
from travel_finance_bot.services.finance import FinanceService
from travel_finance_bot.services.operations import OperationService
from travel_finance_bot.services.trips import TripService


def plan(total=Decimal("100")):
    return BudgetPlan("Тур", "Франция", date(2026, 1, 1), date(2026, 1, 2), 2,
                      total, "USD", "EUR", {ExpenseCategory.FOOD: Decimal(0)})


@pytest.mark.asyncio
async def test_one_snapshot_edit_rounding_and_manual_rate(tmp_path):
    class ChangingProvider(StaticRateProvider):
        calls = 0

        async def get_rates(self, base):
            self.calls += 1
            self.snapshot = RateSnapshot("USD", {"EUR": Decimal("0.8") if self.calls == 1 else Decimal("0.5")})
            return await super().get_rates(base)

    async with open_database(tmp_path / "rates.sqlite3") as db:
        provider = ChangingProvider(RateSnapshot("USD", {}))
        converter = ConversionService(provider, "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        trip_id = await trips.create(1, plan())
        day = date(2026, 1, 1)
        record = await operations.add(1, trip_id, "expense", Decimal("8"), "EUR", day,
                                      category=ExpenseCategory.FOOD)
        assert provider.calls == 1
        assert record.rate == Decimal("1.25")
        assert record.budget_amount == Decimal("10.00")
        edited = await operations.edit_expense(1, record.id, Decimal("0.01"), day, "", ExpenseCategory.FOOD)
        assert edited.rate == Decimal("1.25")
        assert edited.budget_amount == Decimal("0.01")
        with pytest.raises(ValueError, match="одинаковых валют"):
            await operations.add(1, trip_id, "expense", Decimal("10"), "USD", day,
                                 category=ExpenseCategory.FOOD, manual_rate=Decimal("2"))
        manual = await operations.add(1, trip_id, "expense", Decimal("0.01"), "EUR", day,
                                      category=ExpenseCategory.FOOD, manual_rate=Decimal("1.25"))
        assert manual.budget_amount == Decimal("0.01")
        assert len(await operations.history(1, trip_id)) == 2


@pytest.mark.asyncio
async def test_zero_budget_and_large_exact_sum(tmp_path):
    async with open_database(tmp_path / "large.sqlite3") as db:
        converter = ConversionService(StaticRateProvider(RateSnapshot("USD", {"EUR": Decimal("0.8")})), "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        trip_id = await trips.create(1, replace(plan(Decimal(0)), allocations={}))
        day = date(2026, 1, 1)
        await operations.add(1, trip_id, "expense", Decimal("1"), "USD", day,
                             category=ExpenseCategory.FOOD)
        summary = await FinanceService(trips, operations).summarize(1, trip_id, day)
        assert summary.balance == Decimal("-1")
        assert summary.overrun == Decimal("1")
        assert summary.usage_percent is None
        large_id = await trips.create(1, replace(plan(Decimal("1000000000000000000000000000000")), allocations={}))
        for _ in range(3):
            await operations.add(1, large_id, "expense", Decimal("100000000000000000000000000000.01"),
                                 "USD", day, category=ExpenseCategory.FOOD)
        large = await FinanceService(trips, operations).summarize(1, large_id, day)
        assert large.expenses == Decimal("300000000000000000000000000000.03")
        assert large.balance == Decimal("699999999999999999999999999999.97")


def test_large_allocation_cannot_exceed_budget():
    from travel_finance_bot.services.budget.validation import validate_plan

    huge = Decimal("1000000000000000000000000000000")
    candidate = replace(plan(huge), allocations={ExpenseCategory.FOOD: huge}, reserve=Decimal("0.01"))
    with pytest.raises(ValueError, match="превышают"):
        validate_plan(candidate)
