"""Репозиторий путешествий с обязательным ограничением по владельцу."""

from datetime import date
from decimal import Decimal

import aiosqlite

from travel_finance_bot.services.budget.models import BudgetPlan, ExpenseCategory


class TripRepository:
    def __init__(self, db: aiosqlite.Connection):
        self.db = db

    async def ensure_user(self, user_id: int) -> None:
        if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
            raise ValueError("Некорректный идентификатор пользователя")
        await self.db.execute("INSERT OR IGNORE INTO users(id) VALUES (?)", (user_id,))

    async def save_settings(self, user_id: int, preferred_currency: str) -> None:
        await self.ensure_user(user_id)
        await self.db.execute("INSERT INTO user_settings(user_id, preferred_currency) VALUES (?, ?) "
                              "ON CONFLICT(user_id) DO UPDATE SET preferred_currency=excluded.preferred_currency",
                              (user_id, preferred_currency))

    async def get_settings(self, user_id: int) -> str | None:
        row = await (await self.db.execute("SELECT preferred_currency FROM user_settings WHERE user_id=?", (user_id,))).fetchone()
        return row[0] if row else None

    async def create(self, user_id: int, plan: BudgetPlan) -> int:
        await self.ensure_user(user_id)
        cursor = await self.db.execute(
            "INSERT INTO trips(user_id,name,destination_country,start_date,end_date,travelers,total,currency,destination_currency,reserve) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (user_id, plan.name, plan.destination_country, plan.start_date.isoformat(), plan.end_date.isoformat(),
             plan.travelers, str(plan.total), plan.currency, plan.destination_currency, str(plan.reserve)))
        trip_id = cursor.lastrowid
        await self.db.executemany("INSERT INTO allocations(trip_id,category,amount) VALUES (?,?,?)",
                                  [(trip_id, category.value, str(amount)) for category, amount in plan.allocations.items()])
        return trip_id

    async def get(self, user_id: int, trip_id: int) -> BudgetPlan | None:
        row = await (await self.db.execute("SELECT * FROM trips WHERE id=? AND user_id=?", (trip_id, user_id))).fetchone()
        if row is None:
            return None
        allocations = await (await self.db.execute("SELECT category,amount FROM allocations WHERE trip_id=?", (trip_id,))).fetchall()
        return BudgetPlan(row['name'], row['destination_country'], date.fromisoformat(row['start_date']),
                          date.fromisoformat(row['end_date']), row['travelers'], Decimal(row['total']),
                          row['currency'], row['destination_currency'],
                          {ExpenseCategory(item['category']): Decimal(item['amount']) for item in allocations},
                          Decimal(row['reserve']))

    async def list(self, user_id: int, include_archived: bool = False) -> list[tuple[int, BudgetPlan]]:
        rows = await (await self.db.execute("SELECT id FROM trips WHERE user_id=? AND (? OR archived=0) ORDER BY id",
                                          (user_id, int(include_archived)))).fetchall()
        return [(row[0], await self.get(user_id, row[0])) for row in rows]

    async def update(self, user_id: int, trip_id: int, plan: BudgetPlan) -> None:
        cursor = await self.db.execute(
            "UPDATE trips SET name=?,destination_country=?,start_date=?,end_date=?,travelers=?,total=?,currency=?,destination_currency=?,reserve=? "
            "WHERE id=? AND user_id=? AND archived=0",
            (plan.name, plan.destination_country, plan.start_date.isoformat(), plan.end_date.isoformat(), plan.travelers,
             str(plan.total), plan.currency, plan.destination_currency, str(plan.reserve), trip_id, user_id))
        if cursor.rowcount != 1:
            raise LookupError("Путешествие не найдено")
        await self.db.execute("DELETE FROM allocations WHERE trip_id=?", (trip_id,))
        await self.db.executemany("INSERT INTO allocations(trip_id,category,amount) VALUES (?,?,?)",
                                  [(trip_id, category.value, str(amount)) for category, amount in plan.allocations.items()])

    async def select_active(self, user_id: int, trip_id: int) -> None:
        row = await (await self.db.execute("SELECT id FROM trips WHERE id=? AND user_id=? AND archived=0",
                                         (trip_id, user_id))).fetchone()
        if row is None:
            raise LookupError("Путешествие не найдено")
        await self.db.execute("UPDATE trips SET active=0 WHERE user_id=?", (user_id,))
        await self.db.execute("UPDATE trips SET active=1 WHERE id=? AND user_id=?", (trip_id, user_id))

    async def active_id(self, user_id: int) -> int | None:
        row = await (await self.db.execute("SELECT id FROM trips WHERE user_id=? AND active=1", (user_id,))).fetchone()
        return row[0] if row else None

    async def archive(self, user_id: int, trip_id: int) -> None:
        cursor = await self.db.execute("UPDATE trips SET archived=1,active=0 WHERE id=? AND user_id=?", (trip_id, user_id))
        if cursor.rowcount != 1:
            raise LookupError("Путешествие не найдено")
