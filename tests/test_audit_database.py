"""Проверки целостности и изоляции существующей схемы."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import aiosqlite
import pytest

from travel_finance_bot.api.currency import RateSnapshot, StaticRateProvider
from travel_finance_bot.db.connection import open_database
from travel_finance_bot.services.budget import BudgetPlan, BudgetPlanningService, ExpenseCategory
from travel_finance_bot.services.converter import ConversionService
from travel_finance_bot.services.operations import OperationService
from travel_finance_bot.services.trips import TripService


@pytest.mark.asyncio
async def test_foreign_keys_injection_and_owner(tmp_path):
    async with open_database(tmp_path / "audit.sqlite3") as db:
        assert (await db.execute_fetchall("PRAGMA foreign_keys"))[0][0] == 1
        converter = ConversionService(StaticRateProvider(RateSnapshot("USD", {})), "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        plan = BudgetPlan("Тур'); DROP TABLE users; --", "США", date(2026, 1, 1),
                          date(2026, 1, 2), 1, Decimal(10), "USD", "USD")
        trip_id = await trips.create(1, plan)
        assert (await trips.get(1, trip_id)).name == plan.name
        assert (await db.execute_fetchall("SELECT COUNT(*) FROM users"))[0][0] == 1
        with pytest.raises(aiosqlite.IntegrityError):
            await db.execute("INSERT INTO allocations(trip_id,category,amount) VALUES (?,?,?)",
                             (9999, "food", "1"))
        record = await operations.add(1, trip_id, "expense", Decimal(1), "USD", date(2026, 1, 1),
                                      category=ExpenseCategory.FOOD)
        with pytest.raises(LookupError):
            await trips.update(2, trip_id, replace(plan, name="Чужая"))
        with pytest.raises(LookupError):
            await operations.edit_expense(2, record.id, Decimal(2), date(2026, 1, 1), "",
                                          ExpenseCategory.FOOD)
        assert (await trips.get(1, trip_id)).name == plan.name
        assert (await operations.repo.get(1, record.id)).amount == Decimal(1)


@pytest.mark.asyncio
async def test_currency_cannot_change_after_operation(tmp_path):
    async with open_database(tmp_path / "currency.sqlite3") as db:
        converter = ConversionService(StaticRateProvider(RateSnapshot("USD", {})), "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        plan = BudgetPlan("Тур", "США", date(2026, 1, 1), date(2026, 1, 2), 1,
                          Decimal(10), "USD", "USD")
        trip_id = await trips.create(1, plan)
        await operations.add(1, trip_id, "expense", Decimal(1), "USD", date(2026, 1, 1),
                             category=ExpenseCategory.FOOD)
        with pytest.raises(ValueError, match="Нельзя изменить валюту"):
            await trips.update(1, trip_id, replace(plan, currency="EUR"))
        assert (await trips.get(1, trip_id)).currency == "USD"


@pytest.mark.asyncio
async def test_migration_from_v1_preserves_records(tmp_path):
    import sqlite3
    from travel_finance_bot.db.schema import SCHEMA

    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as old:
        old.executescript(SCHEMA.replace("    request_hash TEXT,\n", ""))
        old.execute("PRAGMA user_version = 1")
        old.execute("INSERT INTO users(id) VALUES (7)")
        old.execute("INSERT INTO trips(user_id,name,destination_country,start_date,end_date,travelers,total,currency,destination_currency,reserve) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)", (7, "Старая поездка", "США", "2026-01-01",
                    "2026-01-02", 1, "10.01", "USD", "USD", "0"))
    async with open_database(path) as db:
        assert (await db.execute_fetchall("PRAGMA user_version"))[0][0] == 2
        assert (await db.execute_fetchall("SELECT total FROM trips WHERE user_id=7"))[0][0] == "10.01"
        assert "request_hash" in [row[1] for row in await db.execute_fetchall("PRAGMA table_info(operations)")]


@pytest.mark.asyncio
async def test_repository_rejects_cross_owner_insert(tmp_path):
    async with open_database(tmp_path / "owner.sqlite3") as db:
        converter = ConversionService(StaticRateProvider(RateSnapshot("USD", {})), "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        plan = BudgetPlan("Тур", "США", date(2026, 1, 1), date(2026, 1, 2), 1,
                          Decimal(10), "USD", "USD")
        trip_id = await trips.create(1, plan)
        await trips.create(2, plan)
        with pytest.raises(LookupError):
            await operations.repo.create(2, trip_id, "expense", ExpenseCategory.FOOD,
                                         Decimal(1), "USD", Decimal(1), "ручной", None,
                                         Decimal(1), date(2026, 1, 1), "", None, None)
        assert await operations.history(1, trip_id) == []
