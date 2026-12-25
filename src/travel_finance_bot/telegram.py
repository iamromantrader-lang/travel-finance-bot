"""Сборка диспетчера без запуска сетевого опроса."""

from aiogram import Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from travel_finance_bot.handlers import budget, currency, history, menu, operations, trips
from travel_finance_bot.middlewares.services import ServiceMiddleware


def create_dispatcher(database_path: str, provider=None) -> Dispatcher:
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.update.middleware(ServiceMiddleware(database_path, provider))
    for router in (menu.router, currency.router, trips.router, budget.router, operations.router, history.router):
        dispatcher.include_router(router)
    return dispatcher
