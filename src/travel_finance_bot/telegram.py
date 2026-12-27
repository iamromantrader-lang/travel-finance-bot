"""Сборка диспетчера и изоляция пользовательских диалогов."""

from aiogram import Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage, SimpleEventIsolation
import httpx

from travel_finance_bot.api.cache import CachedRateProvider
from travel_finance_bot.api.exchangerate_host import ExchangeRateHostProvider
from travel_finance_bot.api.reliability import RequestLimiter, ResilientRateProvider
from travel_finance_bot.config import Settings
from travel_finance_bot.diagnostics import handle_error
from travel_finance_bot.handlers import budget, currency, history, menu, operation_currency, operation_delete, operations, trips
from travel_finance_bot.middlewares.guard import UserGuardMiddleware
from travel_finance_bot.middlewares.services import ServiceMiddleware


def create_dispatcher(database_path: str, provider=None, settings: Settings | None = None) -> Dispatcher:
    settings = settings or Settings(database_path=database_path)
    if provider is None and settings.rates_api_key:
        provider = ExchangeRateHostProvider(httpx.AsyncClient(), settings.rates_api_key,
                                            settings.http_timeout)
        provider = ResilientRateProvider(provider,
            RequestLimiter(settings.api_rate_limit or 1, settings.api_rate_period or 86400),
            settings.api_retries, settings.api_backoff, settings.api_max_delay)
    elif provider is not None:
        if settings.api_rate_limit is not None and settings.api_rate_period is not None:
            provider = ResilientRateProvider(provider,
                RequestLimiter(settings.api_rate_limit, settings.api_rate_period),
                settings.api_retries, settings.api_backoff, settings.api_max_delay)
    if provider is not None:
        provider = CachedRateProvider(provider, settings.cache_ttl,
                                      settings.cache_max_stale, settings.cache_max_size)
    dispatcher = Dispatcher(storage=MemoryStorage(), events_isolation=SimpleEventIsolation())
    if provider is not None:
        async def close_provider() -> None:
            await provider.aclose()
        dispatcher.shutdown.register(close_provider)
    dispatcher.update.outer_middleware(UserGuardMiddleware(settings.user_rate_limit, settings.user_rate_period))
    dispatcher.update.middleware(ServiceMiddleware(database_path, provider))
    dispatcher.errors.register(handle_error)
    for router in (menu.router, currency.router, trips.router, budget.router, operations.router,
                   operation_currency.router,
                   operation_delete.router, history.router):
        dispatcher.include_router(router)
    return dispatcher
