"""Проверки операций, курсов и финансовой сводки."""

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


@pytest.mark.asyncio
async def test_operations_and_summary(tmp_path):
    async with open_database(tmp_path / "finance.sqlite3") as db:
        provider = StaticRateProvider(RateSnapshot("USD", {"EUR": Decimal("0.8")}))
        converter = ConversionService(provider, "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        plan = BudgetPlan("Тур", "Франция", date(2026, 1, 1), date(2026, 1, 3), 2,
                          Decimal("100"), "USD", "EUR", {ExpenseCategory.FOOD: Decimal("30")})
        trip_id = await trips.create(1, plan)
        other_id = await trips.create(2, plan)
        day = date(2026, 1, 2)
        expense = await operations.add(1, trip_id, "expense", Decimal("8"), "EUR", day,
                                       category=ExpenseCategory.FOOD, request_id="req-1")
        assert expense.budget_amount == Decimal("10.00")
        assert expense.rate == Decimal("1.25")
        assert await operations.add(1, trip_id, "expense", Decimal("8"), "EUR", day,
                                    category=ExpenseCategory.FOOD, request_id="req-1") == expense
        provider.snapshot = RateSnapshot("USD", {"EUR": Decimal("0.5")})
        edited = await operations.edit_expense(1, expense.id, Decimal("16"), day, "Обед", ExpenseCategory.FOOD)
        assert edited.rate == Decimal("1.25")
        assert edited.budget_amount == Decimal("20.00")
        manual = await operations.add(1, trip_id, "expense", Decimal("60"), "EUR", day,
                                      category=ExpenseCategory.TRANSPORT, manual_rate=Decimal("2"))
        assert manual.rate_source == "ручной"
        await operations.add(1, trip_id, "topup", Decimal("5"), "USD", day)
        assert len(await operations.history(1, trip_id, category=ExpenseCategory.FOOD)) == 1
        assert len(await operations.history(1, trip_id, start=day, end=day)) == 3
        assert await operations.repo.get(2, expense.id) is None
        with pytest.raises(LookupError):
            await operations.edit_expense(2, expense.id, Decimal(1), day, "", ExpenseCategory.FOOD)
        with pytest.raises(LookupError):
            await operations.delete_expense(2, expense.id)
        with pytest.raises(LookupError):
            await operations.history(1, other_id)
        summary = await FinanceService(trips, operations).summarize(1, trip_id, day)
        assert summary.balance == Decimal("-35.00")
        assert summary.overrun == Decimal("35.00")
        assert summary.is_over_budget
        assert summary.by_category[ExpenseCategory.FOOD] == Decimal("20.00")
        assert summary.category_remaining[ExpenseCategory.FOOD] == Decimal("10.00")
        assert summary.average_actual_daily == Decimal("70")
        assert summary.available_daily == Decimal("-17.50")
        await operations.delete_expense(1, expense.id)
        assert len(await operations.history(1, trip_id)) == 2
        with pytest.raises(ValueError):
            await operations.add(1, trip_id, "expense", Decimal("-1"), "USD", day,
                                 category=ExpenseCategory.FOOD)
        with pytest.raises(ValueError):
            await operations.add(1, trip_id, "expense", Decimal(1), "EUR", day,
                                 category=ExpenseCategory.FOOD, manual_rate=Decimal(0))
        await trips.archive(1, trip_id)
        assert len(await operations.history(1, trip_id)) == 2


@pytest.mark.asyncio
async def test_rollback_missing_rate_and_day_boundaries(tmp_path):
    async with open_database(tmp_path / "rollback.sqlite3") as db:
        provider = StaticRateProvider(RateSnapshot("USD", {}))
        converter = ConversionService(provider, "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        plan = BudgetPlan("Тур", "США", date(2026, 1, 1), date(2026, 1, 3), 1,
                          Decimal("30"), "USD", "USD")
        trip_id = await trips.create(1, plan)
        with pytest.raises(ValueError):
            await operations.add(1, trip_id, "expense", Decimal("2"), "EUR", date(2026, 1, 1),
                                 category=ExpenseCategory.FOOD)
        assert await operations.history(1, trip_id) == []
        await operations.add(1, trip_id, "expense", Decimal("3"), "USD", date(2026, 1, 1),
                             category=ExpenseCategory.FOOD)
        finance = FinanceService(trips, operations)
        before = await finance.summarize(1, trip_id, date(2025, 12, 31))
        after = await finance.summarize(1, trip_id, date(2026, 1, 4))
        assert before.average_actual_daily == 0
        assert before.available_daily == Decimal(9)
        assert after.available_daily == 0
        assert after.average_actual_daily == Decimal(1)


@pytest.mark.asyncio
async def test_request_id_conflict_and_user_scope(tmp_path):
    async with open_database(tmp_path / "requests.sqlite3") as db:
        converter = ConversionService(StaticRateProvider(RateSnapshot("USD", {})), "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        plan = BudgetPlan("Тур", "США", date(2026, 1, 1), date(2026, 1, 1), 1,
                          Decimal(10), "USD", "USD")
        first = await trips.create(1, plan)
        second = await trips.create(2, plan)
        day = date(2026, 1, 1)
        original = await operations.add(1, first, "expense", Decimal(1), "USD", day,
                                        category=ExpenseCategory.FOOD, request_id="same")
        assert (await operations.add(1, first, "expense", Decimal(1), "USD", day,
                                     category=ExpenseCategory.FOOD, request_id="same")).id == original.id
        with pytest.raises(ValueError, match="Идентификатор запроса"):
            await operations.add(1, first, "expense", Decimal(2), "USD", day,
                                 category=ExpenseCategory.FOOD, request_id="same")
        assert len(await operations.history(1, first)) == 1
        other = await operations.add(2, second, "expense", Decimal(1), "USD", day,
                                     category=ExpenseCategory.FOOD, request_id="same")
        assert other.id != original.id


@pytest.mark.asyncio
async def test_concurrent_request_id(tmp_path):
    import asyncio

    path = tmp_path / "concurrent.sqlite3"
    async with open_database(path) as first_db, open_database(path) as second_db:
        converter = ConversionService(StaticRateProvider(RateSnapshot("USD", {})), "USD")
        trips = TripService(first_db, BudgetPlanningService(converter))
        trip_id = await trips.create(1, BudgetPlan("Тур", "США", date(2026, 1, 1),
            date(2026, 1, 1), 1, Decimal(10), "USD", "USD"))
        first = OperationService(first_db, converter)
        second = OperationService(second_db, converter)

        async def submit(service):
            return await service.add(1, trip_id, "expense", Decimal(1), "USD",
                                     date(2026, 1, 1), category=ExpenseCategory.FOOD,
                                     request_id="конкурентный")

        results = await asyncio.gather(submit(first), submit(second))
        assert results[0].id == results[1].id
        assert len(await first.history(1, trip_id)) == 1
