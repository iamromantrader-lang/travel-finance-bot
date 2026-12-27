"""Репозиторий финансовых операций."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import aiosqlite

from travel_finance_bot.services.budget.models import ExpenseCategory


@dataclass(frozen=True)
class Operation:
    id: int
    trip_id: int
    kind: str
    category: ExpenseCategory | None
    amount: Decimal
    currency: str
    rate: Decimal
    rate_source: str
    rate_date: date | None
    budget_amount: Decimal
    operation_date: date
    description: str
    request_id: str | None
    request_hash: str | None


def from_row(row: aiosqlite.Row) -> Operation:
    return Operation(row['id'], row['trip_id'], row['kind'],
                     ExpenseCategory(row['category']) if row['category'] else None,
                     Decimal(row['amount']), row['currency'], Decimal(row['rate']),
                     row['rate_source'], date.fromisoformat(row['rate_date']) if row['rate_date'] else None,
                     Decimal(row['budget_amount']), date.fromisoformat(row['operation_date']),
                     row['description'], row['request_id'], row['request_hash'])


class OperationRepository:
    def __init__(self, db: aiosqlite.Connection):
        self.db = db

    async def get(self, user_id: int, operation_id: int) -> Operation | None:
        row = await (await self.db.execute(
            "SELECT o.* FROM operations o JOIN trips t ON t.id=o.trip_id "
            "WHERE o.id=? AND o.user_id=? AND t.user_id=?", (operation_id, user_id, user_id))).fetchone()
        return from_row(row) if row else None

    async def by_request(self, user_id: int, request_id: str) -> Operation | None:
        row = await (await self.db.execute(
            "SELECT o.* FROM operations o JOIN trips t ON t.id=o.trip_id "
            "WHERE o.user_id=? AND o.request_id=? AND t.user_id=?", (user_id, request_id, user_id))).fetchone()
        return from_row(row) if row else None

    async def create(self, user_id: int, trip_id: int, kind: str, category: ExpenseCategory | None,
                     amount: Decimal, currency: str, rate: Decimal, rate_source: str, rate_date: date | None,
                     budget_amount: Decimal, operation_date: date, description: str, request_id: str | None,
                     request_hash: str | None) -> Operation:
        owner = await (await self.db.execute("SELECT 1 FROM trips WHERE id=? AND user_id=?",
                                            (trip_id, user_id))).fetchone()
        if owner is None:
            raise LookupError("Путешествие не найдено")
        cursor = await self.db.execute(
            "INSERT INTO operations(user_id,trip_id,kind,category,amount,currency,rate,rate_source,rate_date,budget_amount,operation_date,description,request_id,request_hash) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, trip_id, kind, category.value if category else None, str(amount), currency,
             str(rate), rate_source, rate_date.isoformat() if rate_date else None,
             str(budget_amount), operation_date.isoformat(), description, request_id, request_hash))
        return await self.get(user_id, cursor.lastrowid)

    async def update(self, user_id: int, operation_id: int, category: ExpenseCategory, amount: Decimal,
                     currency: str, rate: Decimal, rate_source: str, rate_date: date | None,
                     budget_amount: Decimal, operation_date: date, description: str) -> Operation:
        cursor = await self.db.execute(
            "UPDATE operations SET category=?,amount=?,currency=?,rate=?,rate_source=?,rate_date=?,budget_amount=?,operation_date=?,description=? "
            "WHERE id=? AND user_id=? AND kind='expense' AND trip_id IN (SELECT id FROM trips WHERE user_id=?)",
            (category.value, str(amount), currency, str(rate), rate_source,
             rate_date.isoformat() if rate_date else None, str(budget_amount), operation_date.isoformat(),
             description, operation_id, user_id, user_id))
        if cursor.rowcount != 1:
            raise LookupError("Расход не найден")
        return await self.get(user_id, operation_id)

    async def delete_expense(self, user_id: int, operation_id: int) -> None:
        cursor = await self.db.execute(
            "DELETE FROM operations WHERE id=? AND user_id=? AND kind='expense' "
            "AND trip_id IN (SELECT id FROM trips WHERE user_id=?)", (operation_id, user_id, user_id))
        if cursor.rowcount != 1:
            raise LookupError("Расход не найден")

    async def history(self, user_id: int, trip_id: int, start: date | None = None,
                      end: date | None = None, category: ExpenseCategory | None = None) -> list[Operation]:
        rows = await (await self.db.execute(
            "SELECT o.* FROM operations o JOIN trips t ON t.id=o.trip_id "
            "WHERE o.user_id=? AND o.trip_id=? AND t.user_id=? "
            "AND (? IS NULL OR o.operation_date>=?) AND (? IS NULL OR o.operation_date<=?) "
            "AND (? IS NULL OR o.category=?) ORDER BY o.operation_date,o.id",
            (user_id, trip_id, user_id, start.isoformat() if start else None, start.isoformat() if start else None,
             end.isoformat() if end else None, end.isoformat() if end else None,
             category.value if category else None, category.value if category else None))).fetchall()
        return [from_row(row) for row in rows]
