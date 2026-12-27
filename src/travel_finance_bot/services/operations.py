"""Запись финансовых операций с фиксацией применённого курса."""

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext

import aiosqlite

from travel_finance_bot.db.operations import Operation, OperationRepository
from travel_finance_bot.db.trips import TripRepository
from travel_finance_bot.services.budget.models import ExpenseCategory
from travel_finance_bot.services.budget.validation import valid_money
from travel_finance_bot.services.converter import ConversionService, currency_code


@dataclass(frozen=True)
class OperationQuote:
    user_id: int
    trip_id: int
    amount: Decimal
    currency: str
    budget_currency: str
    rate: Decimal
    source: str
    rate_date: date | None
    budget_amount: Decimal
    created_at: datetime


class QuoteExpiredError(ValueError):
    pass


class OperationService:
    def __init__(self, db: aiosqlite.Connection, converter: ConversionService):
        self.db = db
        self.repo = OperationRepository(db)
        self.trips = TripRepository(db)
        self.converter = converter

    async def _trip_currency(self, user_id: int, trip_id: int) -> str:
        row = await (await self.db.execute("SELECT currency FROM trips WHERE id=? AND user_id=? AND archived=0",
                                         (trip_id, user_id))).fetchone()
        if row is None:
            raise LookupError("Путешествие не найдено или архивировано")
        return row[0]

    async def _convert(self, amount: Decimal, currency: str, budget_currency: str,
                       manual_rate: Decimal | None, rate_date: date | None):
        if currency == budget_currency and manual_rate is not None and manual_rate != Decimal(1):
            raise ValueError("Ручной курс для одинаковых валют должен быть равен единице")
        if manual_rate is not None:
            if not isinstance(manual_rate, Decimal) or not manual_rate.is_finite() or manual_rate <= 0:
                raise ValueError("Ручной курс должен быть положительным Decimal")
            converted = self.converter.convert_at_rate(amount, manual_rate, budget_currency)
            return manual_rate, "ручной", rate_date, converted, datetime.now(timezone.utc)
        if currency == budget_currency:
            return Decimal(1), "та же валюта", None, amount, datetime.now(timezone.utc)
        snapshot = await self.converter.provider.get_rates(self.converter.base)
        source_rate = Decimal(1) if currency == snapshot.base else snapshot.rates.get(currency)
        target_rate = Decimal(1) if budget_currency == snapshot.base else snapshot.rates.get(budget_currency)
        for rate in (source_rate, target_rate):
            if not isinstance(rate, Decimal) or not rate.is_finite() or rate <= 0:
                raise ValueError("Валютный курс отсутствует или некорректен")
        with localcontext() as context:
            context.prec = max(50, len(amount.as_tuple().digits) + 35)
            rate = target_rate / source_rate
        converted = self.converter.convert_snapshot(amount, currency, budget_currency, snapshot)
        source = f"{snapshot.source or 'поставщик'} (устаревший курс)" if snapshot.stale else (snapshot.source or "поставщик")
        stamp = snapshot.as_of or snapshot.retrieved_at
        return rate, source, stamp.date() if stamp else None, converted, snapshot.retrieved_at or datetime.now(timezone.utc)

    async def preview(self, user_id: int, trip_id: int, amount: Decimal, currency: str,
                      manual_rate: Decimal | None = None, edit_id: int | None = None) -> OperationQuote:
        valid_money(amount, "Сумма операции")
        currency = currency_code(currency)
        budget_currency = await self._trip_currency(user_id, trip_id)
        old = await self.repo.get(user_id, edit_id) if edit_id else None
        if edit_id and (old is None or old.trip_id != trip_id or old.kind != "expense"):
            raise LookupError("Расход не найден")
        if old and currency == old.currency and amount == old.amount and manual_rate is None:
            rate, source, rate_date = old.rate, old.rate_source, old.rate_date
            converted = old.budget_amount
            created_at = datetime.now(timezone.utc)
        else:
            rate, source, rate_date, converted, created_at = await self._convert(
                amount, currency, budget_currency, manual_rate, None)
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        return OperationQuote(user_id, trip_id, amount, currency, budget_currency, rate, source, rate_date,
                              converted, created_at)

    def _checked_quote(self, quote: OperationQuote, user_id: int, trip_id: int,
                       amount: Decimal, currency: str, budget_currency: str):
        if (quote.user_id != user_id or quote.trip_id != trip_id or quote.amount != amount
                or quote.currency != currency or quote.budget_currency != budget_currency):
            raise ValueError("Предварительный расчёт не соответствует операции")
        max_age = getattr(self.converter.provider, "ttl", 600)
        if "устаревший курс" in quote.source:
            max_age += getattr(self.converter.provider, "max_stale", 0)
        if (datetime.now(timezone.utc) - quote.created_at).total_seconds() > max_age:
            raise QuoteExpiredError("Срок действия курса истёк. Подтвердите обновлённый расчёт")
        return quote.rate, quote.source, quote.rate_date, quote.budget_amount

    async def add(self, user_id: int, trip_id: int, kind: str, amount: Decimal, currency: str,
                  operation_date: date, description: str = "", category: ExpenseCategory | None = None,
                  manual_rate: Decimal | None = None, rate_date: date | None = None,
                  request_id: str | None = None, quote: OperationQuote | None = None) -> Operation:
        if kind not in ("expense", "topup") or (kind == "expense") != isinstance(category, ExpenseCategory):
            raise ValueError("Некорректный вид операции или категория")
        valid_money(amount, "Сумма операции")
        currency = currency_code(currency)
        if not isinstance(operation_date, date) or not isinstance(description, str):
            raise ValueError("Некорректная дата или описание")
        if request_id is not None and (not isinstance(request_id, str) or not request_id.strip()):
            raise ValueError("Некорректный идентификатор запроса")
        fingerprint = hashlib.sha256(json.dumps(
            [trip_id, kind, str(amount), currency, operation_date.isoformat(), description,
             category.value if category else None, str(manual_rate) if manual_rate is not None else None,
             rate_date.isoformat() if rate_date else None], ensure_ascii=False,
            separators=(",", ":")).encode("utf-8")).hexdigest()
        await self.db.execute("BEGIN IMMEDIATE")
        try:
            budget_currency = await self._trip_currency(user_id, trip_id)
            if request_id:
                existing = await self.repo.by_request(user_id, request_id)
                if existing:
                    if existing.request_hash != fingerprint:
                        raise ValueError("Идентификатор запроса уже использован для другой операции")
                    await self.db.commit()
                    return existing
            if quote:
                if manual_rate is not None and manual_rate != quote.rate:
                    raise ValueError("Предварительный расчёт не соответствует ручному курсу")
                rate, source, actual_rate_date, converted = self._checked_quote(
                    quote, user_id, trip_id, amount, currency, budget_currency)
            else:
                rate, source, actual_rate_date, converted, _ = await self._convert(
                    amount, currency, budget_currency, manual_rate, rate_date)
            result = await self.repo.create(user_id, trip_id, kind, category, amount, currency, rate, source,
                                            actual_rate_date, converted, operation_date, description, request_id,
                                            fingerprint if request_id else None)
            await self.db.commit()
            return result
        except Exception:
            await self.db.rollback()
            raise

    async def edit_expense(self, user_id: int, operation_id: int, amount: Decimal,
                           operation_date: date, description: str, category: ExpenseCategory,
                           currency: str | None = None, manual_rate: Decimal | None = None,
                           rate_date: date | None = None, quote: OperationQuote | None = None) -> Operation:
        valid_money(amount, "Сумма операции")
        if not isinstance(category, ExpenseCategory) or not isinstance(operation_date, date) or not isinstance(description, str):
            raise ValueError("Некорректные данные расхода")
        await self.db.execute("BEGIN IMMEDIATE")
        try:
            old = await self.repo.get(user_id, operation_id)
            if old is None or old.kind != "expense":
                raise LookupError("Расход не найден")
            budget_currency = await self._trip_currency(user_id, old.trip_id)
            new_currency = currency_code(currency) if currency is not None else old.currency
            if quote is not None:
                rate, source, actual_rate_date, converted = self._checked_quote(
                    quote, user_id, old.trip_id, amount, new_currency, budget_currency)
            elif new_currency == old.currency and manual_rate is None:
                rate, source, actual_rate_date = old.rate, old.rate_source, old.rate_date
                converted = old.budget_amount if amount == old.amount else self.converter.convert_at_rate(
                    amount, rate, budget_currency)
            else:
                rate, source, actual_rate_date, converted, _ = await self._convert(
                    amount, new_currency, budget_currency, manual_rate, rate_date)
            result = await self.repo.update(user_id, operation_id, category, amount, new_currency, rate,
                                            source, actual_rate_date, converted, operation_date, description)
            await self.db.commit()
            return result
        except Exception:
            await self.db.rollback()
            raise

    async def delete_expense(self, user_id: int, operation_id: int) -> None:
        await self.db.execute("BEGIN IMMEDIATE")
        try:
            await self.repo.delete_expense(user_id, operation_id)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def history(self, user_id: int, trip_id: int, start: date | None = None,
                      end: date | None = None, category: ExpenseCategory | None = None) -> list[Operation]:
        if await self.trips.get(user_id, trip_id) is None:
            raise LookupError("Путешествие не найдено")
        if start is not None and end is not None and start > end:
            raise ValueError("Дата начала фильтра позже даты окончания")
        return await self.repo.history(user_id, trip_id, start, end, category)
