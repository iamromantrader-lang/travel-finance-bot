"""Главная клавиатура и кнопки подтверждения."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

MENU_LABELS = ["💱 Курсы валют", "💵 Конвертер валют", "✈️ Мои путешествия", "💰 Бюджет",
               "🛒 Добавить расход", "➕ Пополнить бюджет", "📋 История операций", "📊 Статистика",
               "⚙️ Настройки", "❓ Помощь"]


def main_menu() -> ReplyKeyboardMarkup:
    rows = [MENU_LABELS[index:index + 2] for index in range(0, len(MENU_LABELS), 2)]
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=label) for label in row] for row in rows],
                               resize_keyboard=True)


def controls() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Назад"), KeyboardButton(text="Отмена")],
                                         [KeyboardButton(text="Главное меню")]], resize_keyboard=True)


def confirmation(prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Подтвердить", callback_data=f"{prefix}:yes"),
        InlineKeyboardButton(text="Отмена", callback_data=f"{prefix}:no")]])


def trip_actions(trip_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Выбрать", callback_data=f"trip:select:{trip_id}"),
        InlineKeyboardButton(text="Изменить", callback_data=f"trip:edit:{trip_id}")], [
        InlineKeyboardButton(text="Архивировать", callback_data=f"trip:archive:{trip_id}")]])


def operation_actions(operation_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Изменить", callback_data=f"op:edit:{operation_id}"),
        InlineKeyboardButton(text="Удалить", callback_data=f"op:delete:{operation_id}")]])
