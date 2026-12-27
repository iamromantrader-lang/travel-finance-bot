"""Проверка клавиатуры выбора валюты."""

from travel_finance_bot.keyboards.currency import currency_choices


def test_destination_currency_is_not_duplicated():
    buttons = [button.callback_data for row in currency_choices("test", "EUR").inline_keyboard
               for button in row]
    assert buttons.count("test:EUR") == 1
