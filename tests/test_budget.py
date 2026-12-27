"""Проверки расчёта бюджета и ошибок входных данных."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from travel_finance_bot.api.currency import CurrencyResponseError, RateSnapshot, StaticRateProvider
from travel_finance_bot.services.budget import BudgetPlan, BudgetPlanningService, ExpenseCategory
from travel_finance_bot.services.converter import ConversionService


@pytest.fixture
def plan():
    return BudgetPlan("Отпуск", "Япония", date(2026, 12, 31), date(2027, 1, 2), 2,
                      Decimal("100.05"), "USD", "JPY",
                      {ExpenseCategory.TRANSPORT: Decimal("30.01"), ExpenseCategory.FOOD: Decimal("20.02")},
                      Decimal("10.01"))


@pytest.fixture
def service():
    rates = StaticRateProvider(RateSnapshot("USD", {"JPY": Decimal("150")}))
    return BudgetPlanningService(ConversionService(rates, "USD"))


async def test_dates_people_and_allocations(service, plan):
    summary = await service.summarize(plan)
    assert summary.duration_days == 3
    assert summary.daily_budget == Decimal("33.35")
    assert summary.per_person_budget == Decimal("50.025")
    assert summary.daily_per_person_budget == Decimal("100.05") / 6
    assert summary.allocated == Decimal("50.03")
    assert summary.reserve == Decimal("10.01")
    assert summary.unallocated == Decimal("40.01")
    assert summary.destination_total == Decimal("15008")


@pytest.mark.parametrize("start,end,days", [
    (date(2026, 5, 1), date(2026, 5, 1), 1),
    (date(2026, 1, 31), date(2026, 2, 2), 3),
    (date(2026, 12, 31), date(2027, 1, 1), 2),
])
async def test_inclusive_dates(service, plan, start, end, days):
    assert (await service.summarize(replace(plan, start_date=start, end_date=end))).duration_days == days


@pytest.mark.parametrize("changes", [
    {"end_date": date(2026, 1, 1)}, {"travelers": 0}, {"travelers": -1},
    {"total": Decimal("-1")}, {"reserve": Decimal("-1")},
    {"allocations": {ExpenseCategory.FOOD: Decimal("-1")}},
    {"allocations": {ExpenseCategory.FOOD: Decimal("100")}},
    {"name": " "}, {"destination_country": " "},
])
async def test_invalid_plan(service, plan, changes):
    with pytest.raises(ValueError):
        await service.summarize(replace(plan, **changes))


async def test_missing_rate(plan):
    service = BudgetPlanningService(ConversionService(StaticRateProvider(RateSnapshot("USD", {"JPY": Decimal(0)})), "USD"))
    with pytest.raises(CurrencyResponseError):
        await service.summarize(plan)


async def test_zero_budget(service, plan):
    summary = await service.summarize(replace(plan, total=Decimal(0), allocations={}, reserve=Decimal(0)))
    assert summary.unallocated == 0
    assert summary.destination_total == 0
