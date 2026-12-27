"""Проверки маршрутов через искусственные Telegram Update."""

from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

import pytest
from aiogram import Bot
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from travel_finance_bot.api.currency import RateSnapshot, StaticRateProvider
from travel_finance_bot.telegram import create_dispatcher
from travel_finance_bot.config import Settings
from travel_finance_bot.db.connection import open_database
from travel_finance_bot.handlers.menu import WELCOME
from travel_finance_bot.keyboards.menu import MENU_LABELS
from travel_finance_bot.middlewares.services import UnavailableRateProvider


@pytest.mark.asyncio
async def test_menu_conversion_and_unavailable_rates(tmp_path):
    sent = []

    async def fake_call(self, method, request_timeout=None):
        sent.append(method)
        return True

    bot = Bot("123456:TEST_TOKEN")
    provider = StaticRateProvider(RateSnapshot("USD", {"EUR": Decimal("0.8")}))
    dispatcher = create_dispatcher(str(tmp_path / "bot.sqlite3"), provider,
                                   Settings(database_path=str(tmp_path / "bot.sqlite3"), user_rate_limit=1000))
    user = User(id=17, is_bot=False, first_name="Тест")
    chat = Chat(id=17, type="private")

    async def send(text, number):
        message = Message(message_id=number, date=datetime.now(), chat=chat, from_user=user, text=text)
        await dispatcher.feed_update(bot, Update(update_id=number, message=message))

    async def click(data, number):
        message = Message(message_id=number, date=datetime.now(), chat=chat, from_user=user, text="Кнопка")
        query = CallbackQuery(id=str(number), from_user=user, chat_instance="test", data=data, message=message)
        await dispatcher.feed_update(bot, Update(update_id=number, callback_query=query))

    with patch.object(Bot, "__call__", fake_call):
        await send("/start", 1)
        welcome = sent[-2]
        assert sent[-1].text == "Выберите основную валюту бюджета:"
        assert welcome.text == WELCOME
        assert welcome.parse_mode == "HTML"
        assert "<b>👋 Добро пожаловать в Travel Finance Bot!</b>" in welcome.text
        assert "<b>Что я умею:</b>" in welcome.text
        assert "✈️ Планировать поездки и вести учёт расходов по каждой из них." in welcome.text
        assert [button.text for row in welcome.reply_markup.keyboard for button in row] == MENU_LABELS
        assert all(len(row) == 2 for row in welcome.reply_markup.keyboard)
        await click("onboard:currency:USD", 90)
        await send("/menu", 100)
        assert sent[-1].text == "<b>Travel Finance Bot</b>\nВыберите раздел."
        expected = (
            "Базовая валюта: <b>USD</b>", "Введите исходную валюту", "Путешествий пока нет",
            "Выберите активное путешествие", "Сначала выберите активную поездку",
            "Сначала выберите активную поездку", "Сначала выберите активную поездку",
            "Выберите активное путешествие", "Основная валюта", "Выберите раздел в меню",
        )
        for number, (label, fragment) in enumerate(zip(MENU_LABELS, expected, strict=True), 101):
            await send("/menu", number + 20)
            before = len(sent)
            await send(label, number)
            assert len(sent) > before, label
            assert fragment in sent[-1].text, label
        await send("/convert", 2)
        other_user = User(id=99, is_bot=False, first_name="Другой")
        other_chat = Chat(id=99, type="private")
        other_message = Message(message_id=61, date=datetime.now(), chat=other_chat,
                                from_user=other_user, text="/convert")
        await dispatcher.feed_update(bot, Update(update_id=61, message=other_message))
        await send("USD", 3)
        await send("EUR", 4)
        await send("NaN", 62)
        await send("Infinity", 63)
        await send("10", 5)
        await send("/cancel", 6)
        await send("/rates", 7)
        for middleware in dispatcher.update.middleware:
            if hasattr(middleware, "provider"):
                middleware.provider = UnavailableRateProvider()
        await send("/rates", 8)
        await send("/trips", 9)
        await click("trip:new", 10)
        for number, value in enumerate(("Тестовая поездка", "Франция", "2026-01-01",
                                         "2026-01-03", "2", "100", "USD", "EUR"), 11):
            await send(value, number)
        await click("trip:confirm:yes", 20)
        await click("trip:select:1", 21)
        await send("/budget", 22)
        await send("/expense", 23)
        await click("expense:category:food", 24)
        for number, value in enumerate(("5", "2026-01-02", "Обед"), 25):
            await send(value, number)
        await click("op:confirm:yes", 31)
        await click("op:confirm:yes", 32)
        await send("/history", 33)
        await send("📊 Статистика", 34)
        await click("op:edit:1", 35)
        await click("expense:category:food", 36)
        for number, value in enumerate(("7", "2026-01-02", "Ужин"), 37):
            await send(value, number)
        await click("op:confirm:yes", 43)
        await click("op:delete:1", 44)
        await click("op:deleteok:1:yes", 45)
        await click("op:deleteok:1:yes", 46)
        await send("💵 Пополнить бюджет", 47)
        for number, value in enumerate(("10", "2026-01-02", "Резерв"), 48):
            await send(value, number)
        await click("op:confirm:yes", 54)
        await send("/history", 55)
        filter_data = next(button.callback_data for item in reversed(sent)
            if getattr(item, "text", "").startswith("<b>📋 История операций</b>\nСтраница")
            for row in item.reply_markup.inline_keyboard for button in row
            if button.text == "Фильтровать")
        await click(filter_data, 56)
        await send("2026-01-01", 57)
        await send("2026-01-03", 58)
        await send("-", 59)
        stranger = User(id=99, is_bot=False, first_name="Другой")
        stranger_message = Message(message_id=60, date=datetime.now(), chat=Chat(id=99, type="private"),
                                   from_user=stranger, text="Кнопка")
        stranger_query = CallbackQuery(id="60", from_user=stranger, chat_instance="test",
                                       data="trip:select:1", message=stranger_message)
        await dispatcher.feed_update(bot, Update(update_id=60, callback_query=stranger_query))
        await click("budget:reserve", 70)
        await send("5", 71)
        await click("budget:category:food", 72)
        await send("20", 73)
        await send("/settings", 74)
        await click("settings:currency:EUR", 75)
        await send("/help", 76)
        await click("trip:edit:1", 77)
        for number, value in enumerate(("Изменённая поездка", "Франция", "2026-01-01",
                                         "2026-01-03", "2", "100", "USD", "EUR"), 78):
            await send(value, number)
        await click("trip:confirm:yes", 86)
        await click("trip:archive:1", 87)
        await click("trip:archiveok:1:yes", 88)
        await click("trip:archiveok:1:yes", 89)
    texts = [getattr(item, "text", None) or "" for item in sent]
    assert any("Выберите раздел" in text for text in texts)
    assert any("8,00 EUR" in text for text in texts)
    assert sum("Сумма или валютные данные некорректны" in text for text in texts) == 2
    other_state = await dispatcher.fsm.get_context(bot, chat_id=99, user_id=99).get_state()
    assert other_state == "ConvertFlow:source"
    assert any("Ввод отменён" in text for text in texts)
    assert any("1 USD = 0,8 EUR" in text for text in texts)
    assert any("тестовый адаптер" in text for text in texts)
    assert any("недоступны" in text for text in texts)
    assert any("Путешествие #1 сохранено" in text for text in texts)
    assert any("Операция #1 сохранена" in text for text in texts)
    assert any("Статистика поездки" in text for text in texts)
    assert any("Расход удалён" in text for text in texts)
    assert any("Пополнение" in text for text in texts)
    assert any("Не распределено" in text for text in texts)
    assert any("Основная валюта: EUR" in text for text in texts)
    assert any("Архивирована" in text or "архивирована" in text for text in texts)
    assert any(getattr(item, "show_alert", False) for item in sent)
    async with open_database(tmp_path / "bot.sqlite3") as db:
        count = (await db.execute_fetchall("SELECT COUNT(*) FROM operations"))[0][0]
        assert count == 1
        row = (await db.execute_fetchall("SELECT name,reserve,archived FROM trips WHERE id=1"))[0]
        assert tuple(row) == ("Изменённая поездка", "5", 1)
        allocation = (await db.execute_fetchall("SELECT amount FROM allocations WHERE trip_id=1 AND category='food'"))[0][0]
        assert allocation == "20"
    from unittest.mock import AsyncMock
    provider.aclose = AsyncMock()
    await dispatcher.emit_shutdown()
    provider.aclose.assert_awaited_once()
    await bot.session.close()
    for router in dispatcher.sub_routers:
        router._parent_router = None


def test_money_display():
    from travel_finance_bot.presenters.finance import money, safe

    assert money(Decimal("10.005"), "USD") == "10,00 USD"
    assert money(Decimal("10000.51"), "JPY") == "10 001 JPY"
    assert safe("<скрипт>") == "&lt;скрипт&gt;"
