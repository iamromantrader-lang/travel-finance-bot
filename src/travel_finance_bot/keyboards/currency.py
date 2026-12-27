"""Единый выбор валюты для настройки и финансовых операций."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


COMMON_CURRENCIES = (
    ("🇷🇺 Рубль (RUB)", "RUB"),
    ("🇺🇸 Доллар (USD)", "USD"),
    ("🇪🇺 Евро (EUR)", "EUR"),
    ("🇨🇳 Юань (CNY)", "CNY"),
)


def currency_choices(prefix: str, destination: str | None = None,
                     current: str | None = None) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=label, callback_data=f"{prefix}:{code}")
             for label, code in COMMON_CURRENCIES[index:index + 2]]
            for index in (0, 2)]
    if destination and destination not in {code for _, code in COMMON_CURRENCIES}:
        rows.append([InlineKeyboardButton(text=f"Валюта назначения ({destination})",
                                        callback_data=f"{prefix}:{destination}")])
    rows.append([InlineKeyboardButton(text="🌍 Другая валюта", callback_data=f"{prefix}:other")])
    if current:
        rows.append([InlineKeyboardButton(text=f"✅ Оставить текущую ({current})",
                                        callback_data=f"{prefix}:keep")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def change_currency() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="💱 Изменить валюту", callback_data="operation:currency:open")]])
