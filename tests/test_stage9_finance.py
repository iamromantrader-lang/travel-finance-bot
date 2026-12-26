"""Регрессии по курсам, настройкам пользователя и сохранности операций."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from travel_finance_bot.api.currency import RateSnapshot, StaticRateProvider
from travel_finance_bot.db.connection import open_database
from travel_finance_bot.services.budget import BudgetPlan, BudgetPlanningService, ExpenseCategory
from travel_finance_bot.services.converter import ConversionService
from travel_finance_bot.services.operations import OperationService
from travel_finance_bot.services.trips import TripService


@pytest.mark.asyncio
async def test_preferred_currency_does_not_change_existing_finances(tmp_path):
    path = tmp_path / "settings.sqlite3"
    provider = StaticRateProvider(RateSnapshot("USD", {"RUB": Decimal("90"), "EUR": Decimal("0.8")}))
    async with open_database(path) as db:
        converter = ConversionService(provider, "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        trip_id = await trips.create(1, BudgetPlan("Тур", "Китай", date(2027, 2, 1),
            date(2027, 2, 3), 1, Decimal("1000"), "USD", "CNY"))
        await trips.select_active(1, trip_id)
        topup = await operations.add(1, trip_id, "topup", Decimal("200"), "USD",
                                     date(2027, 2, 2), request_id="пополнение")
        await trips.set_preferred_currency(1, "RUB")
        assert await trips.preferred_currency(1) == "RUB"
        await trips.set_preferred_currency(1, "EUR")
        assert await trips.preferred_currency(1) == "EUR"
        assert await trips.active_id(1) == trip_id
        assert (await trips.get(1, trip_id)).currency == "USD"
        assert (await operations.repo.get(1, topup.id)).budget_amount == Decimal("200")
        assert await trips.preferred_currency(2) is None
        assert await trips.active_id(2) is None
    async with open_database(path) as db:
        converter = ConversionService(provider, "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        assert await trips.preferred_currency(1) == "EUR"
        assert await trips.active_id(1) == trip_id
        assert len(await operations.history(1, trip_id)) == 1
        assert (await operations.repo.get(1, topup.id)).request_id == "пополнение"


@pytest.mark.asyncio
async def test_cross_rate_preview_and_saved_operation_use_snapshot(tmp_path):
    stamp = datetime(2026, 12, 26, 15, 48, tzinfo=timezone.utc)
    provider = StaticRateProvider(RateSnapshot("USD", {"EUR": Decimal("0.8"),
        "RUB": Decimal("80")}, as_of=stamp))
    async with open_database(tmp_path / "rates.sqlite3") as db:
        converter = ConversionService(provider, "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        trip_id = await trips.create(1, BudgetPlan("Тур", "Франция", date(2027, 1, 1),
            date(2027, 1, 5), 1, Decimal("100"), "EUR", "EUR"))
        preview, snapshot = await converter.convert_with_snapshot(Decimal("80"), "RUB", "EUR")
        assert preview == Decimal("0.80")
        record = await operations.add(1, trip_id, "expense", Decimal("80"), "RUB",
                                      date(2027, 1, 4), category=ExpenseCategory.FOOD,
                                      request_id="курс")
        assert record.budget_amount == preview
        assert record.rate == Decimal("0.01")
        assert record.rate_date == stamp.date()
        assert record.operation_date == date(2027, 1, 4)
        assert snapshot.base == "USD"
        assert (await operations.add(1, trip_id, "expense", Decimal("80"), "RUB",
            date(2027, 1, 4), category=ExpenseCategory.FOOD, request_id="курс")).id == record.id
        provider.snapshot = RateSnapshot("USD", {"EUR": Decimal("0.5"), "RUB": Decimal("100")})
        edited = await operations.edit_expense(1, record.id, record.amount, record.operation_date,
                                               "Обед", ExpenseCategory.TRANSPORT)
        assert edited.id == record.id
        assert edited.rate == record.rate
        assert edited.rate_date == record.rate_date
        assert edited.budget_amount == record.budget_amount


@pytest.mark.asyncio
async def test_equal_currency_uses_unit_rate_without_provider(tmp_path):
    class UnavailableProvider:
        async def get_rates(self, base):
            raise AssertionError("Запрос к API не требуется")

    async with open_database(tmp_path / "equal.sqlite3") as db:
        converter = ConversionService(UnavailableProvider(), "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        trip_id = await trips.create(1, BudgetPlan("Тур", "США", date(2027, 1, 1),
            date(2027, 1, 2), 1, Decimal("20"), "USD", "USD"))
        record = await operations.add(1, trip_id, "topup", Decimal("5"), "USD",
                                      date(2027, 1, 1))
        assert record.rate == Decimal(1)
        assert record.budget_amount == Decimal("5")
        assert record.rate_date is None


@pytest.mark.asyncio
async def test_confirm_uses_preview_snapshot_once_and_rejects_expired_quote(tmp_path):
    class CountingProvider:
        calls = 0
        snapshot = RateSnapshot("USD", {"RUB": Decimal("80"), "EUR": Decimal("0.8")},
                                as_of=datetime(2026, 12, 26, tzinfo=timezone.utc))

        async def get_rates(self, base):
            self.calls += 1
            assert base == "USD"
            return self.snapshot

    provider = CountingProvider()
    async with open_database(tmp_path / "snapshot.sqlite3") as db:
        converter = ConversionService(provider, "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        trip_id = await trips.create(1, BudgetPlan("Тур", "Франция", date(2027, 1, 1),
            date(2027, 1, 2), 1, Decimal("20"), "EUR", "EUR"))
        quote = await operations.preview(1, trip_id, Decimal("80"), "RUB")
        assert provider.calls == 1
        provider.snapshot = RateSnapshot("USD", {"RUB": Decimal("100"), "EUR": Decimal("0.5")})
        record = await operations.add(1, trip_id, "expense", Decimal("80"), "RUB",
            date(2027, 1, 1), category=ExpenseCategory.FOOD, quote=quote, request_id="один")
        assert provider.calls == 1
        assert record.budget_amount == quote.budget_amount == Decimal("0.80")
        assert record.rate_date == quote.rate_date
        old_quote = replace(quote, created_at=datetime.now(timezone.utc) - timedelta(days=1))
        with pytest.raises(ValueError, match="Срок действия курса"):
            await operations.add(1, trip_id, "expense", Decimal("80"), "RUB",
                date(2027, 1, 2), category=ExpenseCategory.FOOD, quote=old_quote,
                request_id="просрочен")
        assert len(await operations.history(1, trip_id)) == 1


@pytest.mark.asyncio
async def test_edit_amount_refreshes_rate_but_metadata_keeps_old_rate(tmp_path):
    provider = StaticRateProvider(RateSnapshot("USD", {"RUB": Decimal("80"),
        "EUR": Decimal("0.8")}, as_of=datetime(2026, 12, 26, tzinfo=timezone.utc)))
    async with open_database(tmp_path / "edit-rate.sqlite3") as db:
        converter = ConversionService(provider, "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        trip_id = await trips.create(1, BudgetPlan("Тур", "Франция", date(2027, 1, 1),
            date(2027, 1, 2), 1, Decimal("20"), "EUR", "EUR"))
        record = await operations.add(1, trip_id, "expense", Decimal("80"), "RUB",
            date(2027, 1, 1), category=ExpenseCategory.FOOD)
        provider.snapshot = RateSnapshot("USD", {"RUB": Decimal("100"),
            "EUR": Decimal("0.5")}, as_of=datetime(2027, 1, 1, tzinfo=timezone.utc))
        old = await operations.preview(1, trip_id, Decimal("80"), "RUB", edit_id=record.id)
        assert old.rate == record.rate
        new = await operations.preview(1, trip_id, Decimal("100"), "RUB", edit_id=record.id)
        assert new.rate == Decimal("0.005")
        edited = await operations.edit_expense(1, record.id, Decimal("100"),
            record.operation_date, record.description, ExpenseCategory.FOOD,
            currency="RUB", quote=new)
        assert edited.id == record.id
        assert edited.budget_amount == Decimal("0.50")
        assert edited.rate_date == date(2027, 1, 1)
