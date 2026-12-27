"""Выбор валюты при первом запуске и в финансовых операциях."""

from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch

import pytest
from aiogram import Bot
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from travel_finance_bot.api.currency import RateSnapshot, StaticRateProvider
from travel_finance_bot.config import Settings
from travel_finance_bot.db.connection import open_database
from travel_finance_bot.handlers.menu import WELCOME
from travel_finance_bot.keyboards.currency import currency_choices
from travel_finance_bot.services.budget import BudgetPlan, BudgetPlanningService, ExpenseCategory
from travel_finance_bot.services.converter import ConversionService
from travel_finance_bot.services.operations import OperationService
from travel_finance_bot.services.trips import TripService
from travel_finance_bot.telegram import create_dispatcher


class BotUi:
    def __init__(self, path, provider, user_id=1):
        self.sent = []
        self.bot = Bot("123456:TEST_TOKEN")
        self.dispatcher = create_dispatcher(str(path), provider,
            Settings(database_path=str(path), user_rate_limit=1000))
        self.user = User(id=user_id, is_bot=False, first_name="Тест")
        self.chat = Chat(id=user_id, type="private")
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


def provider():
    return StaticRateProvider(RateSnapshot("USD", {
        "EUR": Decimal("0.8"), "RUB": Decimal("80"), "CNY": Decimal("7"),
        "JPY": Decimal("150")}))


def test_destination_currency_is_not_duplicated():
    buttons = [button.callback_data for row in currency_choices("test", "EUR").inline_keyboard
               for button in row]
    assert buttons.count("test:EUR") == 1


async def setup_trip(path, rates):
    async with open_database(path) as db:
        trips = TripService(db, BudgetPlanningService(ConversionService(rates, "USD")))
        trip_id = await trips.create(1, BudgetPlan("Тур", "Япония", date(2027, 1, 1),
            date(2027, 1, 31), 1, Decimal("100"), "USD", "JPY"))
        await trips.select_active(1, trip_id)
        await trips.set_preferred_currency(1, "EUR")
    return trip_id


@pytest.mark.asyncio
async def test_first_start_manual_currency_restart_and_existing_data(tmp_path):
    path = tmp_path / "onboarding.sqlite3"
    rates = provider()
    ui = BotUi(path, rates)
    try:
        with patch.object(Bot, "__call__", ui.call):
            first = await ui.send("/start")
            assert first[0].text == WELCOME
            assert first[1].text == "Выберите основную валюту бюджета:"
            rows = first[1].reply_markup.inline_keyboard
            assert [[button.text for button in row] for row in rows] == [
                ["🇷🇺 Рубль (RUB)", "🇺🇸 Доллар (USD)"],
                ["🇪🇺 Евро (EUR)", "🇨🇳 Юань (CNY)"], ["🌍 Другая валюта"]]
            await ui.click("onboard:currency:other")
            assert "трёхбуквенный" in (await ui.send("US"))[-1].text
            assert (await ui.send("🚫 Отмена"))[-1].text.startswith("🚫")
            assert len(await ui.send("/start")) == 2
            await ui.click("onboard:currency:other")
            assert "KWD" in (await ui.send("kwd"))[-1].text
            repeated = await ui.click("onboard:currency:USD")
            assert any(getattr(item, "show_alert", False) for item in repeated)
    finally:
        await ui.close()
    async with open_database(path) as db:
        trips = TripService(db, BudgetPlanningService(ConversionService(rates, "USD")))
        assert await trips.preferred_currency(1) == "KWD"
        old_trip = await trips.create(2, BudgetPlan("Старая поездка", "США", date(2027, 1, 1),
            date(2027, 1, 3), 1, Decimal("20"), "USD", "USD"))
    ui = BotUi(path, rates)
    try:
        with patch.object(Bot, "__call__", ui.call):
            again = await ui.send("/start")
            assert [item.text for item in again] == [WELCOME, "Выберите основную валюту бюджета:"]
            assert again[-1].reply_markup.inline_keyboard[-1][0].text == "✅ Оставить текущую (KWD)"
            await ui.click("onboard:currency:keep")
            assert len(await ui.send("Главное меню")) == 1
    finally:
        await ui.close()
    old_ui = BotUi(path, rates, user_id=2)
    try:
        with patch.object(Bot, "__call__", old_ui.call):
            assert [item.text for item in await old_ui.send("/start")] == [
                WELCOME, "Выберите основную валюту бюджета:"]
            await old_ui.click("onboard:currency:USD")
    finally:
        await old_ui.close()
    async with open_database(path) as db:
        assert (await db.execute_fetchall("SELECT name FROM trips WHERE id=?", (old_trip,)))[0][0] == "Старая поездка"


@pytest.mark.asyncio
async def test_common_currency_and_trip_default(tmp_path):
    path = tmp_path / "default.sqlite3"
    rates = provider()
    ui = BotUi(path, rates)
    try:
        with patch.object(Bot, "__call__", ui.call):
            await ui.send("/start")
            await ui.click("onboard:currency:RUB")
            await ui.click("trip:new")
            for value in ("Поездка", "Китай", "01.01.2027", "03.01.2027", "1", "50"):
                result = await ui.send(value)
            assert "по умолчанию RUB" in result[-1].text
            await ui.send("-")
            await ui.send("CNY")
            await ui.click("trip:confirm:yes")
    finally:
        await ui.close()
    async with open_database(path) as db:
        trips = TripService(db, BudgetPlanningService(ConversionService(rates, "USD")))
        assert await trips.preferred_currency(1) == "RUB"
        assert (await trips.get(1, 1)).currency == "RUB"


@pytest.mark.asyncio
async def test_default_and_selected_operation_currencies(tmp_path):
    path = tmp_path / "operations.sqlite3"
    rates = provider()
    trip_id = await setup_trip(path, rates)
    ui = BotUi(path, rates)
    context = ui.dispatcher.fsm.get_context(ui.bot, chat_id=1, user_id=1)
    try:
        with patch.object(Bot, "__call__", ui.call):
            await ui.send("/expense")
            prompt = await ui.click("expense:category:food")
            assert any("сумму в USD" in item.text for item in prompt if getattr(item, "text", None))
            await ui.send("5")
            assert await context.get_state() == "OperationFlow:operation_date"
            stale = await ui.click("operation:currency:open")
            assert any(getattr(item, "show_alert", False) for item in stale)
            await ui.send("01.01.2027")
            await ui.send("Пропустить описание")
            await ui.click("op:confirm:yes")
            await ui.send("💵 Пополнить бюджет")
            await ui.send("3")
            await ui.send("01.01.2027")
            await ui.send("Пропустить описание")
            await ui.click("op:confirm:yes")
            await ui.send("/expense")
            await ui.click("expense:category:food")
            await ui.click("operation:currency:open")
            selected = await ui.click("operation:currency:JPY")
            assert any("сумму в JPY" in item.text for item in selected if getattr(item, "text", None))
            await ui.send("4")
            await ui.send("01.01.2027")
            await ui.send("Пропустить описание")
            await ui.send("1,25")
            await ui.click("op:confirm:yes")
            await ui.send("/expense")
            await ui.click("expense:category:food")
            await ui.click("operation:currency:open")
            await ui.click("operation:currency:EUR")
            await ui.send("4")
            await ui.send("01.01.2027")
            await ui.send("Пропустить описание")
            await ui.send("Использовать доступный курс")
            await ui.click("op:confirm:yes")
            await ui.click("op:edit:3")
            await ui.click("expense:category:food")
            assert "JPY" in (await context.get_data())["currency"]
            await ui.send("-")
            await ui.send("-")
            await ui.send("-")
            await ui.send("1,25")
            await ui.click("op:confirm:yes")
            assert await context.get_state() is None
    finally:
        await ui.close()
    async with open_database(path) as db:
        trips = TripService(db, BudgetPlanningService(ConversionService(rates, "USD")))
        operations = OperationService(db, ConversionService(rates, "USD"))
        records = await operations.history(1, trip_id)
        assert len(records) == 4
        assert [item.currency for item in records] == ["USD", "USD", "JPY", "EUR"]
        assert records[2].rate_source == "ручной"
        assert records[3].rate_source != "ручной"
        assert await trips.preferred_currency(1) == "EUR"
        assert (await trips.get(1, trip_id)).currency == "USD"


@pytest.mark.asyncio
async def test_custom_topup_cancel_back_and_repeated_confirmation(tmp_path):
    path = tmp_path / "custom-topup.sqlite3"
    rates = provider()
    trip_id = await setup_trip(path, rates)
    ui = BotUi(path, rates)
    context = ui.dispatcher.fsm.get_context(ui.bot, chat_id=1, user_id=1)
    try:
        with patch.object(Bot, "__call__", ui.call):
            await ui.send("💵 Пополнить бюджет")
            choices = await ui.click("operation:currency:open")
            buttons = [button for row in choices[-2].reply_markup.inline_keyboard for button in row]
            assert [button.callback_data for button in buttons].count("operation:currency:JPY") == 1
            await ui.click("operation:currency:other")
            assert "трёхбуквенный" in (await ui.send("US"))[-1].text
            selected = await ui.send("KWD")
            assert any("сумму в KWD" in item.text for item in selected if getattr(item, "text", None))
            await ui.send("2")
            await ui.send("01.01.2027")
            await ui.send("Пропустить описание")
            await ui.send("1,1")
            await ui.click("op:confirm:yes")
            repeated = await ui.click("op:confirm:yes")
            assert any(getattr(item, "show_alert", False) for item in repeated)
            await ui.send("💵 Пополнить бюджет")
            await ui.send("🚫 Отмена")
            assert await context.get_state() is None
            await ui.send("/expense")
            await ui.click("expense:category:food")
            await ui.click("operation:currency:open")
            await ui.send("🔙 Назад")
            assert await context.get_state() == "OperationFlow:amount"
            assert (await context.get_data())["currency"] == "USD"
            await ui.send("🚫 Отмена")
    finally:
        await ui.close()
    async with open_database(path) as db:
        operations = OperationService(db, ConversionService(rates, "USD"))
        records = await operations.history(1, trip_id)
        assert len(records) == 1
        assert records[0].currency == "KWD"
        assert records[0].rate_source == "ручной"


@pytest.mark.asyncio
async def test_restart_and_settings_change_only_preferred_currency(tmp_path):
    path = tmp_path / "settings.sqlite3"
    rates = provider()
    trip_id = await setup_trip(path, rates)
    async with open_database(path) as db:
        operations = OperationService(db, ConversionService(rates, "USD"))
        await operations.add(1, trip_id, "expense", Decimal("4"), "USD",
                             date(2027, 1, 1), category=ExpenseCategory.FOOD)
    ui = BotUi(path, rates)
    try:
        with patch.object(Bot, "__call__", ui.call):
            start = await ui.send("/start")
            assert start[0].text == WELCOME
            assert start[1].reply_markup.inline_keyboard[-1][0].text == "✅ Оставить текущую (EUR)"
            await ui.click("onboard:currency:USD")
            settings = await ui.send("⚙️ Настройки")
            assert settings[-1].reply_markup.inline_keyboard[-1][0].text == "✅ Оставить текущую (USD)"
            await ui.click("settings:currency:other")
            assert "трёхбуквенный" in (await ui.send("XX"))[-1].text
            await ui.send("KWD")
            await ui.send("/settings")
            await ui.click("settings:currency:keep")
            assert len(await ui.send("Главное меню")) == 1
            await ui.send("/start")
            await ui.click("onboard:currency:RUB")
            stale = await ui.click("onboard:currency:keep")
            assert any(getattr(item, "show_alert", False) for item in stale)
    finally:
        await ui.close()
    async with open_database(path) as db:
        trips = TripService(db, BudgetPlanningService(ConversionService(rates, "USD")))
        operations = OperationService(db, ConversionService(rates, "USD"))
        assert await trips.preferred_currency(1) == "RUB"
        assert (await trips.get(1, trip_id)).currency == "USD"
        record = (await operations.history(1, trip_id))[0]
        assert (record.amount, record.currency) == (Decimal("4"), "USD")
