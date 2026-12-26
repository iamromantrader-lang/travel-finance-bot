"""История операций, фильтры и постраничная навигация."""

from datetime import date

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from travel_finance_bot.keyboards.menu import controls, operation_actions
from travel_finance_bot.presenters.dates import DATE_HINT, format_date, parse_date
from travel_finance_bot.presenters.finance import format_rate, money, safe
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
        InlineKeyboardButton(text="Фильтровать", callback_data="history:filter"),
        InlineKeyboardButton(text="Сбросить фильтр", callback_data="history:reset")]])


def category_controls() -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="Все категории", callback_data="history:category:all")]]
    rows.extend([[InlineKeyboardButton(text=label, callback_data=f"history:category:{category.value}")]
                 for category, label in CATEGORY_LABELS.items()])
    return InlineKeyboardMarkup(inline_keyboard=rows)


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
    category_name = CATEGORY_LABELS[ExpenseCategory(data["history_category"])] if data.get("history_category") else "все"
    filters = (f"Период: {format_date(date.fromisoformat(data['history_start'])) if data.get('history_start') else 'без ограничения'}"
               f" - {format_date(date.fromisoformat(data['history_end'])) if data.get('history_end') else 'без ограничения'}\n"
               f"Категория: {category_name}")
    await message.answer((f"История операций. Страница {page + 1}.\n" if selected else "Операций нет.\n") + filters,
                         reply_markup=history_controls(page, len(selected)))
    for item in selected:
        label = CATEGORY_LABELS[item.category] if item.category else "Пополнение"
        await message.answer(
            f"#{item.id} {safe(label)}\nДата операции: {format_date(item.operation_date)}\n"
            f"{money(item.amount, item.currency)} → {money(item.budget_amount, plan.currency)}\n"
            f"Курс: 1 {item.currency} = {format_rate(item.rate)} {plan.currency}\n"
            f"Источник курса: {safe(item.rate_source)}\n"
            f"Дата курса: {format_date(item.rate_date) if item.rate_date else 'не указана (ручной ввод)' if item.rate_source == 'ручной' else 'не указана'}\n"
            f"Описание: {safe(item.description) or 'не указано'}",
            reply_markup=operation_actions(item.id) if item.kind == "expense" else None, parse_mode="HTML")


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
    await callback.message.answer(f"Дата начала: {DATE_HINT}. Нажмите Без ограничения для пропуска.",
                                  reply_markup=controls("Без ограничения"))
    await callback.answer()


@router.message(HistoryFlow.start)
async def start_date(message: Message, state: FSMContext) -> None:
    try:
        value = None if message.text in ("-", "Без ограничения") else parse_date(message.text or "").isoformat()
    except ValueError:
        await message.answer(f"Введите корректную дату: {DATE_HINT}, или нажмите Без ограничения.")
        return
    await state.update_data(history_start=value)
    await state.set_state(HistoryFlow.end)
    await message.answer(f"Дата окончания: {DATE_HINT}. Нажмите Без ограничения для пропуска.",
                         reply_markup=controls("Без ограничения"))


@router.message(HistoryFlow.end)
async def end_date(message: Message, state: FSMContext) -> None:
    try:
        value = None if message.text in ("-", "Без ограничения") else parse_date(message.text or "").isoformat()
        start = (await state.get_data()).get("history_start")
        if start and value and start > value:
            raise ValueError
    except ValueError:
        await message.answer(f"Введите дату окончания не раньше начала: {DATE_HINT}, или нажмите Без ограничения.")
        return
    await state.update_data(history_end=value)
    await state.set_state(HistoryFlow.category)
    await message.answer("Выберите категорию или все категории.", reply_markup=category_controls())


@router.message(HistoryFlow.category)
async def category(message: Message, state: FSMContext, trips, operations) -> None:
    try:
        value = None if message.text in ("-", "Все категории") else ExpenseCategory(message.text or "").value
    except ValueError:
        await message.answer("Выберите категорию кнопкой или отправьте '-' для всех.", reply_markup=category_controls())
        return
    await state.update_data(history_category=value)
    await state.set_state(None)
    await show(message, message.from_user.id, state, trips, operations)


@router.callback_query(F.data.startswith("history:category:"))
async def category_button(callback: CallbackQuery, state: FSMContext, trips, operations) -> None:
    if await state.get_state() != HistoryFlow.category.state:
        await callback.answer("Диалог устарел", show_alert=True)
        return
    raw = callback.data.rsplit(":", 1)[1]
    try:
        value = None if raw == "all" else ExpenseCategory(raw).value
    except ValueError:
        await callback.answer("Категория недоступна", show_alert=True)
        return
    await state.update_data(history_category=value)
    await state.set_state(None)
    await show(callback.message, callback.from_user.id, state, trips, operations)
    await callback.answer()


@router.callback_query(F.data == "history:reset")
async def reset_filter(callback: CallbackQuery, state: FSMContext, trips, operations) -> None:
    await state.clear()
    await show(callback.message, callback.from_user.id, state, trips, operations)
    await callback.answer()
