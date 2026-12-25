"""История операций, фильтры и постраничная навигация."""

from datetime import date

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from travel_finance_bot.keyboards.menu import controls, operation_actions
from travel_finance_bot.presenters.finance import money, safe
from travel_finance_bot.services.budget.models import CATEGORY_LABELS, ExpenseCategory
from travel_finance_bot.states.dialogs import HistoryFlow

router = Router()
PAGE_SIZE = 5


def history_controls(page: int, count: int) -> InlineKeyboardMarkup:
    buttons = []
    if page > 0:
        buttons.append(InlineKeyboardButton(text="Назад", callback_data=f"history:page:{page - 1}"))
    if count == PAGE_SIZE:
        buttons.append(InlineKeyboardButton(text="Далее", callback_data=f"history:page:{page + 1}"))
    return InlineKeyboardMarkup(inline_keyboard=[buttons, [
        InlineKeyboardButton(text="Фильтровать", callback_data="history:filter")]])


async def show(message: Message, user_id: int, state: FSMContext, trips, operations, page: int = 0) -> None:
    trip_id = await trips.active_id(user_id)
    if trip_id is None:
        await message.answer("Сначала выберите активную поездку.")
        return
    data = await state.get_data()
    records = await operations.history(user_id, trip_id,
        date.fromisoformat(data["history_start"]) if data.get("history_start") else None,
        date.fromisoformat(data["history_end"]) if data.get("history_end") else None,
        ExpenseCategory(data["history_category"]) if data.get("history_category") else None)
    plan = await trips.get(user_id, trip_id)
    selected = records[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    await message.answer(f"История операций. Страница {page + 1}." if selected else "Операций нет.",
                         reply_markup=history_controls(page, len(selected)))
    for item in selected:
        label = CATEGORY_LABELS[item.category] if item.category else "Пополнение"
        await message.answer(
            f"#{item.id} {safe(label)} · {item.operation_date.isoformat()}\n"
            f"{money(item.amount, item.currency)} → {money(item.budget_amount, plan.currency)}\n"
            f"{safe(item.description)}", reply_markup=operation_actions(item.id) if item.kind == "expense" else None, parse_mode="HTML")


@router.message(Command("history"))
@router.message(F.text == "📋 История операций")
async def history(message: Message, state: FSMContext, trips, operations) -> None:
    await state.clear()
    await show(message, message.from_user.id, state, trips, operations)


@router.callback_query(F.data.startswith("history:page:"))
async def page(callback: CallbackQuery, state: FSMContext, trips, operations) -> None:
    try:
        number = int(callback.data.rsplit(":", 1)[1])
        if number < 0 or number > 10000:
            raise ValueError
        await show(callback.message, callback.from_user.id, state, trips, operations, number)
    except (ValueError, LookupError):
        await callback.answer("Страница недоступна", show_alert=True)
        return
    await callback.answer()


@router.callback_query(F.data == "history:filter")
async def filter_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(HistoryFlow.start)
    await callback.message.answer("Дата начала в формате ГГГГ-ММ-ДД или '-' без ограничения.",
                                  reply_markup=controls())
    await callback.answer()


@router.message(HistoryFlow.start)
async def start_date(message: Message, state: FSMContext) -> None:
    try:
        value = None if message.text == "-" else date.fromisoformat(message.text or "").isoformat()
    except ValueError:
        await message.answer("Введите корректную дату или '-'.")
        return
    await state.update_data(history_start=value)
    await state.set_state(HistoryFlow.end)
    await message.answer("Дата окончания в формате ГГГГ-ММ-ДД или '-'.")


@router.message(HistoryFlow.end)
async def end_date(message: Message, state: FSMContext) -> None:
    try:
        value = None if message.text == "-" else date.fromisoformat(message.text or "").isoformat()
        start = (await state.get_data()).get("history_start")
        if start and value and start > value:
            raise ValueError
    except ValueError:
        await message.answer("Введите корректную дату окончания или '-'.")
        return
    await state.update_data(history_end=value)
    await state.set_state(HistoryFlow.category)
    await message.answer("Код категории или '-' для всех: " + ", ".join(item.value for item in ExpenseCategory))


@router.message(HistoryFlow.category)
async def category(message: Message, state: FSMContext, trips, operations) -> None:
    try:
        value = None if message.text == "-" else ExpenseCategory(message.text or "").value
    except ValueError:
        await message.answer("Введите предложенный код категории или '-'.")
        return
    await state.update_data(history_category=value)
    await state.set_state(None)
    await show(message, message.from_user.id, state, trips, operations)
