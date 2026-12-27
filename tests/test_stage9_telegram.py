"""Проверки пользовательских экранов через искусственные Telegram Update."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import pytest
from aiogram import Bot
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from travel_finance_bot.api.currency import CurrencyNetworkError, RateSnapshot, StaticRateProvider
from travel_finance_bot.config import Settings
from travel_finance_bot.db.connection import open_database
from travel_finance_bot.services.budget import BudgetPlan, BudgetPlanningService, ExpenseCategory
from travel_finance_bot.services.converter import ConversionService
from travel_finance_bot.services.operations import OperationService
from travel_finance_bot.services.trips import TripService
from travel_finance_bot.telegram import create_dispatcher


@pytest.mark.asyncio
async def test_rates_follow_preference_and_budget_shows_allocations(tmp_path):
    path = tmp_path / "ui.sqlite3"
    stamp = datetime(2026, 12, 26, 15, 48, tzinfo=timezone.utc)
    provider = StaticRateProvider(RateSnapshot("USD", {"RUB": Decimal("80"),
        "EUR": Decimal("0.8")}, as_of=stamp, source="тестовый адаптер"))
    async with open_database(path) as db:
        trips = TripService(db, BudgetPlanningService(ConversionService(provider, "USD")))
        trip_id = await trips.create(1, BudgetPlan("Китай", "Китай", date(2027, 2, 25),
            date(2027, 2, 28), 2, Decimal("1000"), "USD", "CNY",
            {ExpenseCategory.FOOD: Decimal("150")}, Decimal("100")))
        await trips.select_active(1, trip_id)
        await trips.set_preferred_currency(1, "RUB")

    sent = []

    async def fake_call(self, method, request_timeout=None):
        sent.append(method)
        return True

    bot = Bot("123456:TEST_TOKEN")
    dispatcher = create_dispatcher(str(path), provider,
        Settings(database_path=str(path), user_rate_limit=1000))
    user = User(id=1, is_bot=False, first_name="Тест")
    chat = Chat(id=1, type="private")

    async def send(value, number):
        message = Message(message_id=number, date=datetime.now(), chat=chat,
                          from_user=user, text=value)
        await dispatcher.feed_update(bot, Update(update_id=number, message=message))
        return sent[-1]

    async def click(value, number):
        message = Message(message_id=number, date=datetime.now(), chat=chat,
                          from_user=user, text="Кнопка")
        query = CallbackQuery(id=str(number), from_user=user, chat_instance="test",
                              data=value, message=message)
        await dispatcher.feed_update(bot, Update(update_id=number, callback_query=query))
        return sent[-1]

    try:
        with patch.object(Bot, "__call__", fake_call):
            rub = await send("/rates", 1)
            assert "RUB" in rub.text
            assert "Обновлено: 26.12.2026, 15:48 UTC" in rub.text
            assert "тестовый адаптер" in rub.text
            assert "2026-12-26T" not in rub.text

            await send("/settings", 2)
            await click("settings:currency:EUR", 3)
            eur = await send("/rates", 4)
            assert "EUR" in eur.text
            assert "RUB" in eur.text
            assert "Обновлено: 26.12.2026, 15:48 UTC" in eur.text

            budget = await send("/budget", 5)
            assert "Китай" in budget.text
            assert "Питание" in budget.text
            assert "150,00 USD" in budget.text
            assert "100,00 USD" in budget.text
            assert "750,00 USD" in budget.text

            await click("budget:category:food", 6)
            prompt = [item.text for item in sent if getattr(item, "text", None)][-1]
            assert "Питание" in prompt
            assert "150,00 USD" in prompt
            assert "900,00 USD" in prompt
            await send("901", 7)
            failure = sent[-1].text
            assert "900,00 USD" in failure
            assert await dispatcher.fsm.get_context(bot, chat_id=1, user_id=1).get_state()
            await send("200,50", 8)
            updated = sent[-1].text
            assert "200,50 USD" in updated
            assert "Питание" in updated

            await send("/expense", 10)
            await click("expense:category:food", 11)
            await send("5", 12)
            await send("25.02.2027", 14)
            await send("Пропустить описание", 15)
            confirmation = next(item.text for item in reversed(sent)
                                if getattr(item, "text", None))
            assert "Питание" in confirmation
            assert "25.02.2027" in confirmation
            assert "5,00 USD" in confirmation
            await click("op:confirm:bogus", 16)
            assert await dispatcher.fsm.get_context(bot, chat_id=1, user_id=1).get_state() == "OperationFlow:confirm"
            await click("op:confirm:back", 17)
            assert await dispatcher.fsm.get_context(bot, chat_id=1, user_id=1).get_state() == "OperationFlow:description"
            await send("Пропустить описание", 18)
            assert await dispatcher.fsm.get_context(bot, chat_id=1, user_id=1).get_state() == "OperationFlow:confirm"
            await click("op:confirm:yes", 19)
            await click("op:confirm:yes", 20)
            await send("💵 Пополнить бюджет", 21)
            await send("3", 22)
            await send("25.02.2027", 24)
            await send("Пропустить описание", 25)
            assert await dispatcher.fsm.get_context(bot, chat_id=1, user_id=1).get_state() == "OperationFlow:confirm"
            await send("🚫 Отмена", 26)
            assert await dispatcher.fsm.get_context(bot, chat_id=1, user_id=1).get_state() is None
            await send("/expense", 29)
            await click("expense:category:food", 30)
            await send("🔙 Назад", 31)
            context = dispatcher.fsm.get_context(bot, chat_id=1, user_id=1)
            assert await context.get_state() == "OperationFlow:category"
            await click("expense:category:food", 32)
            await click("operation:currency:open", 33)
            await click("operation:currency:EUR", 34)
            await send("10", 33)
            await send("25.02.2027", 35)
            await send("Пропустить описание", 36)
            await send("Использовать доступный курс", 37)
            data = await context.get_data()
            expired = replace(data["quote"],
                              created_at=datetime.now(timezone.utc) - timedelta(days=1))
            await context.update_data(quote=expired)
            await click("op:confirm:yes", 38)
            refreshed = (await context.get_data())["quote"]
            assert refreshed.created_at > expired.created_at
            assert await context.get_state() == "OperationFlow:confirm"
            await context.update_data(quote=expired)
            with patch.object(OperationService, "preview", side_effect=CurrencyNetworkError("недоступен")):
                await click("op:confirm:yes", 39)
            assert await context.get_state() == "OperationFlow:manual_rate"
            await send("1,25", 40)
            assert await context.get_state() == "OperationFlow:confirm"
            manual_confirmation = next(item.text for item in reversed(sent)
                                       if getattr(item, "text", None))
            assert "Дата курса: не указана (ручной ввод)" in manual_confirmation
            assert (await context.get_data())["quote"].rate_date is None
            await click("op:confirm:yes", 41)
            await click("op:confirm:yes", 42)
            await send("/history", 43)
            assert any("Дата курса: не указана (ручной ввод)" in item.text
                       for item in sent if getattr(item, "text", None))
            filter_data = next(button.callback_data for item in reversed(sent)
                if getattr(item, "text", "").startswith("<b>📋 История операций</b>\nСтраница")
                for row in item.reply_markup.inline_keyboard for button in row
                if button.text == "Фильтровать")
            before = len(sent)
            await click(filter_data, 44)
            buttons = [button.text for item in sent[before:] if getattr(item, "reply_markup", None)
                       and getattr(item.reply_markup, "keyboard", None)
                       for row in item.reply_markup.keyboard for button in row]
            assert "Без ограничения" in buttons
    finally:
        await dispatcher.emit_shutdown()
        await bot.session.close()
        for router in dispatcher.sub_routers:
            router._parent_router = None

    async with open_database(path) as db:
        trips = TripService(db, BudgetPlanningService(ConversionService(provider, "USD")))
        assert await trips.preferred_currency(1) == "EUR"
        assert (await trips.get(1, trip_id)).currency == "USD"
        assert (await trips.get(1, trip_id)).allocations[ExpenseCategory.FOOD] == Decimal("200.50")
        count = (await db.execute_fetchall("SELECT COUNT(*) FROM operations"))[0][0]
        assert count == 2
        manual_rate_date = (await db.execute_fetchall(
            "SELECT rate_date FROM operations WHERE rate_source='ручной'"))[0][0]
        assert manual_rate_date is None


@pytest.mark.asyncio
async def test_history_filters_include_topups_at_date_boundaries(tmp_path):
    path = tmp_path / "history.sqlite3"
    provider = StaticRateProvider(RateSnapshot("USD", {}))
    async with open_database(path) as db:
        converter = ConversionService(provider, "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        trip_id = await trips.create(1, BudgetPlan("Тур", "США", date(2027, 1, 1),
            date(2027, 1, 3), 1, Decimal("100"), "USD", "USD"))
        await operations.add(1, trip_id, "expense", Decimal("10"), "USD",
                             date(2027, 1, 1), category=ExpenseCategory.FOOD)
        await operations.add(1, trip_id, "topup", Decimal("20"), "USD",
                             date(2027, 1, 3))
        first = await operations.history(1, trip_id, date(2027, 1, 1), date(2027, 1, 1))
        last = await operations.history(1, trip_id, date(2027, 1, 3), date(2027, 1, 3))
        all_records = await operations.history(1, trip_id, date(2027, 1, 1), date(2027, 1, 3))
        food = await operations.history(1, trip_id, category=ExpenseCategory.FOOD)
        assert [item.kind for item in first] == ["expense"]
        assert [item.kind for item in last] == ["topup"]
        assert {item.kind for item in all_records} == {"expense", "topup"}
        assert [item.kind for item in food] == ["expense"]
