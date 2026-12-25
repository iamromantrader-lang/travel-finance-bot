"""Бюджет, распределение, статистика и настройки."""

from dataclasses import replace
from decimal import Decimal, InvalidOperation

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from travel_finance_bot.keyboards.menu import controls, main_menu
from travel_finance_bot.presenters.finance import money, summary_text
from travel_finance_bot.services.budget.models import CATEGORY_LABELS, ExpenseCategory
from travel_finance_bot.services.converter import currency_code
from travel_finance_bot.states.dialogs import BudgetFlow, SettingsFlow

router = Router()


def budget_actions() -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="Изменить резерв", callback_data="budget:reserve")]]
    rows.extend([[InlineKeyboardButton(text=label, callback_data=f"budget:category:{category.value}")]
                 for category, label in CATEGORY_LABELS.items()])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def active_plan(user_id: int, trips):
    trip_id = await trips.active_id(user_id)
    if trip_id is None:
        raise LookupError("Выберите активное путешествие в разделе Мои путешествия.")
    return trip_id, await trips.get(user_id, trip_id)


@router.message(Command("budget"))
@router.message(F.text == "💰 Бюджет")
async def show_budget(message: Message, trips) -> None:
    try:
        trip_id, plan = await active_plan(message.from_user.id, trips)
        text = (f"<b>Бюджет поездки</b>\n{money(plan.total, plan.currency)}\n"
                f"Резерв: {money(plan.reserve, plan.currency)}\n"
                f"Поездка #{trip_id}")
        await message.answer(text, reply_markup=budget_actions(), parse_mode="HTML")
    except LookupError as exc:
        await message.answer(str(exc), reply_markup=main_menu())


@router.callback_query(F.data == "budget:reserve")
@router.callback_query(F.data.startswith("budget:category:"))
async def choose_budget_field(callback: CallbackQuery, state: FSMContext, trips) -> None:
    try:
        await active_plan(callback.from_user.id, trips)
    except LookupError:
        await callback.answer("Активная поездка не выбрана", show_alert=True)
        return
    await state.clear()
    field = callback.data.split(":")[-1]
    await state.update_data(budget_field=field)
    await state.set_state(BudgetFlow.amount)
    await callback.message.answer("Введите новую сумму в валюте бюджета.", reply_markup=controls())
    await callback.answer()


@router.message(BudgetFlow.amount)
async def update_budget(message: Message, state: FSMContext, trips) -> None:
    try:
        amount = Decimal((message.text or "").replace(",", "."))
        trip_id, plan = await active_plan(message.from_user.id, trips)
        field = (await state.get_data())["budget_field"]
        if field == "reserve":
            plan = replace(plan, reserve=amount)
        else:
            allocations = dict(plan.allocations)
            allocations[ExpenseCategory(field)] = amount
            plan = replace(plan, allocations=allocations)
        await trips.update(message.from_user.id, trip_id, plan)
    except (InvalidOperation, ValueError, LookupError) as exc:
        await message.answer(f"Не удалось изменить бюджет: {str(exc)}")
        return
    await state.clear()
    await message.answer("Бюджет обновлён.", reply_markup=main_menu())


@router.message(F.text == "📊 Статистика")
async def show_statistics(message: Message, trips, finance) -> None:
    try:
        trip_id, plan = await active_plan(message.from_user.id, trips)
        result = await finance.summarize(message.from_user.id, trip_id)
        await message.answer(summary_text(result, plan.currency), reply_markup=main_menu(), parse_mode="HTML")
    except LookupError as exc:
        await message.answer(str(exc))


@router.message(Command("settings"))
@router.message(F.text == "⚙️ Настройки")
async def settings(message: Message, state: FSMContext, trips) -> None:
    await state.clear()
    current = await trips.preferred_currency(message.from_user.id)
    await state.set_state(SettingsFlow.currency)
    await message.answer(f"Основная валюта: {current or 'не задана'}. Введите новый трёхбуквенный код.",
                         reply_markup=controls())


@router.message(SettingsFlow.currency)
async def set_currency(message: Message, state: FSMContext, trips) -> None:
    try:
        code = currency_code(message.text or "")
        await trips.set_preferred_currency(message.from_user.id, code)
    except ValueError:
        await message.answer("Введите трёхбуквенный код валюты.")
        return
    await state.clear()
    await message.answer(f"Основная валюта: {code}.", reply_markup=main_menu())
