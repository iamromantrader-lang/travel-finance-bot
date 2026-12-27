"""Состояния ввода валют, поездок и операций."""

from aiogram.fsm.state import State, StatesGroup


class ConvertFlow(StatesGroup):
    source = State()
    target = State()
    amount = State()


class TripFlow(StatesGroup):
    name = State()
    country = State()
    start = State()
    end = State()
    travelers = State()
    total = State()
    currency = State()
    destination_currency = State()
    confirm = State()


class OperationFlow(StatesGroup):
    category = State()
    amount = State()
    currency = State()
    operation_date = State()
    description = State()
    manual_rate = State()
    confirm = State()


class BudgetFlow(StatesGroup):
    category = State()
    amount = State()


class SettingsFlow(StatesGroup):
    currency = State()


class OnboardingFlow(StatesGroup):
    currency = State()


class HistoryFlow(StatesGroup):
    start = State()
    end = State()
    category = State()
