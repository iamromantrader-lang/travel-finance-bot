"""Регрессии постраничной истории через искусственные Telegram Update."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from aiogram import Bot
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from travel_finance_bot.api.currency import RateSnapshot, StaticRateProvider
from travel_finance_bot.config import Settings
from travel_finance_bot.db.connection import open_database
from travel_finance_bot.services.budget import BudgetPlan, BudgetPlanningService, ExpenseCategory
from travel_finance_bot.services.converter import ConversionService
from travel_finance_bot.services.operations import OperationService
from travel_finance_bot.services.trips import TripService
from travel_finance_bot.telegram import create_dispatcher


class Ui:
    def __init__(self, path, provider):
        self.sent = []
        self.bot = Bot("123456:TEST_TOKEN")
        self.dispatcher = create_dispatcher(str(path), provider,
            Settings(database_path=str(path), user_rate_limit=1000))
        self.user = User(id=1, is_bot=False, first_name="Тест")
        self.chat = Chat(id=1, type="private")
        self.number = 0

    async def call(self, method, request_timeout=None):
        self.sent.append(method)
        return True

    async def send(self, value):
        self.number += 1
        message = Message(message_id=self.number, date=datetime.now(), chat=self.chat,
                          from_user=self.user, text=value)
        start = len(self.sent)
        await self.dispatcher.feed_update(self.bot, Update(update_id=self.number, message=message))
        return self.sent[start:]

    async def click(self, value):
        self.number += 1
        message = Message(message_id=self.number, date=datetime.now(), chat=self.chat,
                          from_user=self.user, text="Кнопка")
        query = CallbackQuery(id=str(self.number), from_user=self.user, chat_instance="test",
                              data=value, message=message)
        start = len(self.sent)
        await self.dispatcher.feed_update(self.bot, Update(update_id=self.number, callback_query=query))
        return self.sent[start:]

    async def close(self):
        await self.dispatcher.emit_shutdown()
        await self.bot.session.close()
        for router in self.dispatcher.sub_routers:
            router._parent_router = None


def header(items):
    return next(item for item in items if getattr(item, "text", "")
                and (item.text.startswith("<b>📋 История операций</b>\nСтраница")
                     or item.text.startswith("<b>📋 История операций</b>\n\nОпераций нет")))


def button(item, label):
    return next((entry.callback_data for row in item.reply_markup.inline_keyboard
                 for entry in row if entry.text == label), None)


def record_ids(items):
    return [int(item.text.split()[0][4:]) for item in items
            if getattr(item, "text", "") and item.text.startswith("<b>#")]


def reply_labels(items):
    return [entry.text for item in items
            for row in (getattr(getattr(item, "reply_markup", None), "keyboard", None) or [])
            for entry in row]


@pytest.mark.asyncio
async def test_history_page_boundaries_and_navigation(tmp_path):
    path = tmp_path / "pages.sqlite3"
    provider = StaticRateProvider(RateSnapshot("USD", {}))
    async with open_database(path) as db:
        converter = ConversionService(provider, "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        trip_id = await trips.create(1, BudgetPlan("Тур", "США", date(2027, 1, 1),
            date(2027, 1, 31), 1, Decimal("100"), "USD", "USD"))
        await trips.select_active(1, trip_id)
        ui = Ui(path, provider)
        try:
            with patch.object(Bot, "__call__", ui.call):
                current = 0
                for count, pages in ((0, 0), (1, 1), (4, 1), (5, 1),
                                     (6, 2), (10, 2), (11, 3)):
                    while current < count:
                        current += 1
                        await operations.add(1, trip_id, "expense", Decimal("1"), "USD",
                            date(2027, 1, 1) + timedelta(days=current - 1),
                            category=ExpenseCategory.FOOD, description=f"Запись {current}")
                    first = await ui.send("/history")
                    first_header = header(first)
                    assert len(record_ids(first)) == min(count, 5)
                    assert button(first_header, "🔙 Назад") is None
                    assert (button(first_header, "Далее") is not None) == (pages > 1)
                    if pages == 0:
                        assert "Операций нет" in first_header.text
                        continue
                    seen = record_ids(first)
                    current_header = first_header
                    for page_number in range(2, pages + 1):
                        next_data = button(current_header, "Далее")
                        assert next_data is not None
                        next_items = await ui.click(next_data)
                        current_header = header(next_items)
                        assert f"Страница {page_number}" in current_header.text
                        assert button(current_header, "🔙 Назад") is not None
                        seen.extend(record_ids(next_items))
                    assert button(current_header, "Далее") is None
                    assert len(seen) == len(set(seen)) == count
                    if pages > 1:
                        previous = await ui.click(button(current_header, "🔙 Назад"))
                        assert f"Страница {pages - 1}" in header(previous).text
        finally:
            await ui.close()


@pytest.mark.asyncio
async def test_filtered_page_changes_and_stale_callbacks(tmp_path):
    path = tmp_path / "filtered.sqlite3"
    provider = StaticRateProvider(RateSnapshot("USD", {}))
    async with open_database(path) as db:
        converter = ConversionService(provider, "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        trip_id = await trips.create(1, BudgetPlan("Тур", "США", date(2027, 2, 1),
            date(2027, 2, 28), 1, Decimal("100"), "USD", "USD"))
        await trips.select_active(1, trip_id)
        for number in range(11):
            await operations.add(1, trip_id, "expense", Decimal("1"), "USD",
                date(2027, 2, 1) + timedelta(days=number),
                category=ExpenseCategory.FOOD if number < 6 else ExpenseCategory.TRANSPORT)
        ui = Ui(path, provider)
        try:
            with patch.object(Bot, "__call__", ui.call):
                initial = header(await ui.send("/history"))
                await ui.click(button(initial, "Фильтровать"))
                blocked = await ui.click(button(initial, "Далее"))
                assert any(getattr(item, "show_alert", False) for item in blocked)
                assert not any("<b>📋 История операций</b>\nСтраница" in item.text for item in blocked
                               if getattr(item, "text", None))
                await ui.send("01.02.2027")
                category_items = await ui.send("06.02.2027")
                category_message = next(item for item in category_items
                    if getattr(getattr(item, "reply_markup", None), "inline_keyboard", None))
                filtered = header(await ui.click(button(category_message, "🍽️ Питание")))
                assert "Питание" in filtered.text
                assert "01.02.2027" in filtered.text
                assert "06.02.2027" in filtered.text
                outdated = await ui.click(button(initial, "Далее"))
                assert any(getattr(item, "show_alert", False) for item in outdated)
                for legacy in ("history:filter", "history:reset"):
                    rejected = await ui.click(legacy)
                    assert any(getattr(item, "show_alert", False) for item in rejected)
                second = await ui.click(button(filtered, "Далее"))
                assert len(record_ids(second)) == 1
                assert "Питание" in header(second).text
                assert button(header(second), "Далее") is None
                deleted_id = record_ids(second)[0]
                await operations.delete_expense(1, deleted_id)
                stale = await ui.click(button(filtered, "Далее"))
                assert "Страница 1" in header(stale).text
                assert not any("Операций нет" in item.text for item in stale
                               if getattr(item, "text", None))
                assert len(await operations.history(1, trip_id,
                    date(2027, 2, 1), date(2027, 2, 6), ExpenseCategory.FOOD)) == 5
                old = await ui.click("history:page:9999")
                assert not any("Операций нет" in item.text for item in old
                               if getattr(item, "text", None))
        finally:
            await ui.close()


@pytest.mark.asyncio
async def test_context_keyboards_and_unfinished_operations(tmp_path):
    path = tmp_path / "keyboards.sqlite3"
    provider = StaticRateProvider(RateSnapshot("USD", {}))
    async with open_database(path) as db:
        converter = ConversionService(provider, "USD")
        trips = TripService(db, BudgetPlanningService(converter))
        operations = OperationService(db, converter)
        trip_id = await trips.create(1, BudgetPlan("Тур", "США", date(2027, 2, 1),
            date(2027, 2, 28), 1, Decimal("100"), "USD", "USD"))
        await trips.select_active(1, trip_id)
        ui = Ui(path, provider)
        context = ui.dispatcher.fsm.get_context(ui.bot, chat_id=1, user_id=1)
        try:
            with patch.object(Bot, "__call__", ui.call):
                await ui.send("🛒 Добавить расход")
                amount_prompt = await ui.click("expense:category:food")
                assert "-" not in next(item.text for item in amount_prompt
                                       if getattr(item, "text", None))
                back = await ui.send("🔙 Назад")
                assert await context.get_state() == "OperationFlow:category"
                assert any(getattr(getattr(item, "reply_markup", None), "inline_keyboard", None)
                           for item in back)
                menu = await ui.send("Главное меню")
                assert await context.get_state() is None
                assert "💱 Курсы валют" in reply_labels(menu)
                assert "Без ограничения" not in reply_labels(menu)

                new_topup = await ui.send("💵 Пополнить бюджет")
                assert "-" not in next(item.text for item in new_topup
                                       if getattr(item, "text", None))
                await ui.send("3")
                date_prompt = await ui.send("USD")
                assert "-" not in next(item.text for item in date_prompt
                                       if getattr(item, "text", None))
                description_prompt = await ui.send("25.02.2027")
                assert "-" not in next(item.text for item in description_prompt
                                       if getattr(item, "text", None))
                description = await ui.send("Пропустить описание")
                assert await context.get_state() == "OperationFlow:confirm"
                assert "Без ограничения" not in reply_labels(description)
                cancelled = await ui.send("🚫 Отмена")
                assert await context.get_state() is None
                assert "💱 Курсы валют" in reply_labels(cancelled)
                assert await operations.history(1, trip_id) == []

                initial = header(await ui.send("/history"))
                dates = await ui.click(button(initial, "Фильтровать"))
                assert "Без ограничения" in reply_labels(dates)
                end = await ui.send("Без ограничения")
                assert "Без ограничения" in reply_labels(end)
                category_items = await ui.send("Без ограничения")
                category_message = next(item for item in category_items
                    if getattr(getattr(item, "reply_markup", None), "inline_keyboard", None))
                finished = await ui.click(button(category_message, "Все категории"))
                assert await context.get_state() is None
                assert "💱 Курсы валют" in reply_labels(finished)
                assert "Без ограничения" not in reply_labels(finished)

                record = await operations.add(1, trip_id, "expense", Decimal("5"),
                    "USD", date(2027, 2, 25), category=ExpenseCategory.FOOD)
                await ui.click(f"op:edit:{record.id}")
                edit_prompt = await ui.click("expense:category:food")
                assert "-" in next(item.text for item in edit_prompt
                                   if getattr(item, "text", None))
                await ui.send("-")
                await ui.send("-")
                await ui.send("-")
                await ui.send("-")
                assert await context.get_state() == "OperationFlow:confirm"
                await ui.send("Главное меню")
                assert await context.get_state() is None
                assert (await operations.repo.get(1, record.id)).amount == Decimal("5")

                await ui.send("/budget")
                await ui.click("budget:reserve")
                updated = await ui.send("20")
                assert "💱 Курсы валют" in reply_labels(updated)
                assert (await trips.get(1, trip_id)).reserve == Decimal("20")
                assert (await trips.get(1, trip_id)).total == Decimal("100")
        finally:
            await ui.close()
