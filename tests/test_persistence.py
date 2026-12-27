"""Проверки схемы, путешествий и изоляции владельцев."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from travel_finance_bot.api.currency import RateSnapshot, StaticRateProvider
from travel_finance_bot.db.connection import open_database
from travel_finance_bot.services.budget import BudgetPlan, BudgetPlanningService, ExpenseCategory
from travel_finance_bot.services.converter import ConversionService
from travel_finance_bot.services.trips import TripService


@pytest.fixture
def plan():
    return BudgetPlan("Поездка", "Япония", date(2026, 12, 31), date(2027, 1, 2), 2,
                      Decimal("100.05"), "USD", "JPY", {ExpenseCategory.FOOD: Decimal("30.01")}, Decimal("10"))


def services(db):
    converter = ConversionService(StaticRateProvider(RateSnapshot("USD", {"JPY": Decimal(150), "EUR": Decimal("0.8")})), "USD")
    return TripService(db, BudgetPlanningService(converter)), converter


@pytest.mark.asyncio
async def test_schema_reopen_and_trips(tmp_path, plan):
    path = tmp_path / "trips.sqlite3"
    async with open_database(path) as db:
        trips, _ = services(db)
        first = await trips.create(1, plan)
        second = await trips.create(1, replace(plan, name="Вторая"))
        await trips.select_active(1, first)
        await trips.select_active(1, second)
        assert await trips.active_id(1) == second
        assert len(await trips.list(1)) == 2
        assert await trips.budget(1, second)
        await trips.set_preferred_currency(1, "eur")
        with pytest.raises(LookupError):
            await trips.get(2, first)
        with pytest.raises(LookupError):
            await trips.select_active(2, first)
        await trips.archive(1, second)
        assert await trips.active_id(1) is None
        assert len(await trips.list(1)) == 1
    async with open_database(path) as db:
        trips, _ = services(db)
        assert len(await trips.list(1, include_archived=True)) == 2
        assert await trips.preferred_currency(1) == "EUR"
        await trips.update(1, first, replace(plan, total=Decimal("200")))
        assert (await trips.get(1, first)).total == Decimal("200")
        assert (await db.execute_fetchall("PRAGMA user_version"))[0][0] == 2
