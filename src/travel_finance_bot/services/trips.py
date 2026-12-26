"""Управление путешествиями и настройками пользователя."""

import aiosqlite

from travel_finance_bot.db.trips import TripRepository
from travel_finance_bot.services.budget import BudgetPlan, BudgetPlanningService
from travel_finance_bot.services.budget.validation import validate_plan
from travel_finance_bot.services.converter import currency_code


class TripService:
    def __init__(self, db: aiosqlite.Connection, planner: BudgetPlanningService):
        self.db = db
        self.repo = TripRepository(db)
        self.planner = planner

    async def create(self, user_id: int, plan: BudgetPlan) -> int:
        validate_plan(plan)
        await self.db.execute("BEGIN IMMEDIATE")
        try:
            trip_id = await self.repo.create(user_id, plan)
            await self.db.commit()
            return trip_id
        except Exception:
            await self.db.rollback()
            raise

    async def list(self, user_id: int, include_archived: bool = False):
        return await self.repo.list(user_id, include_archived)

    async def get(self, user_id: int, trip_id: int) -> BudgetPlan:
        plan = await self.repo.get(user_id, trip_id)
        if plan is None:
            raise LookupError("Путешествие не найдено")
        return plan

    async def budget(self, user_id: int, trip_id: int):
        return await self.planner.summarize(await self.get(user_id, trip_id))

    def distribution(self, plan: BudgetPlan):
        return self.planner.distribution(plan)

    def max_allocation(self, plan: BudgetPlan, field: str):
        return self.planner.max_allocation(plan, field)

    async def update(self, user_id: int, trip_id: int, plan: BudgetPlan) -> None:
        validate_plan(plan)
        await self.db.execute("BEGIN IMMEDIATE")
        try:
            current = await self.get(user_id, trip_id)
            if current.currency != plan.currency:
                row = await (await self.db.execute("SELECT 1 FROM operations WHERE trip_id=? AND user_id=? LIMIT 1",
                                                 (trip_id, user_id))).fetchone()
                if row:
                    raise ValueError("Нельзя изменить валюту бюджета после финансовых операций")
            await self.repo.update(user_id, trip_id, plan)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def select_active(self, user_id: int, trip_id: int) -> None:
        await self.db.execute("BEGIN IMMEDIATE")
        try:
            await self.repo.select_active(user_id, trip_id)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def active_id(self, user_id: int) -> int | None:
        return await self.repo.active_id(user_id)

    async def archive(self, user_id: int, trip_id: int) -> None:
        await self.db.execute("BEGIN IMMEDIATE")
        try:
            await self.repo.archive(user_id, trip_id)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def set_preferred_currency(self, user_id: int, currency: str) -> None:
        currency = currency_code(currency)
        await self.db.execute("BEGIN IMMEDIATE")
        try:
            await self.repo.save_settings(user_id, currency)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def preferred_currency(self, user_id: int) -> str | None:
        return await self.repo.get_settings(user_id)
