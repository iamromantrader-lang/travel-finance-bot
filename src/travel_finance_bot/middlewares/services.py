"""Соединение с базой и сервисы на время обработки Update."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from travel_finance_bot.api.currency import CurrencyNetworkError
from travel_finance_bot.db.connection import open_database
from travel_finance_bot.services.budget import BudgetPlanningService
from travel_finance_bot.services.converter import ConversionService
from travel_finance_bot.services.finance import FinanceService
from travel_finance_bot.services.operations import OperationService
from travel_finance_bot.services.trips import TripService


class UnavailableRateProvider:
    async def get_rates(self, base: str):
        raise CurrencyNetworkError("Поставщик валютных данных не настроен")

    async def get_supported_currencies(self) -> frozenset[str]:
        raise CurrencyNetworkError("Поставщик валютных данных не настроен")


class ServiceMiddleware(BaseMiddleware):
    def __init__(self, database_path: str, provider=None):
        self.database_path = database_path
        self.provider = provider or UnavailableRateProvider()

    async def __call__(self, handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
                       event: TelegramObject, data: dict[str, Any]) -> Any:
        async with open_database(self.database_path) as db:
            converter = ConversionService(self.provider, "USD")
            trips = TripService(db, BudgetPlanningService(converter))
            operations = OperationService(db, converter)
            data.update(converter=converter, trips=trips, operations=operations,
                        finance=FinanceService(trips, operations), rate_provider=self.provider)
            return await handler(event, data)
