"""История операций, фильтры и постраничная навигация."""

from datetime import date
from uuid import uuid4

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from travel_finance_bot.keyboards.menu import controls, main_menu, operation_actions
from travel_finance_bot.presenters.dates import DATE_HINT, format_date, parse_date
from travel_finance_bot.presenters.finance import format_rate, money, safe
from travel_finance_bot.services.budget.models import CATEGORY_LABELS, ExpenseCategory
from travel_finance_bot.states.dialogs import HistoryFlow

router = Router()
PAGE_SIZE = 5


def history_controls(page: int, total: int, token: str) -> InlineKeyboardMarkup:
    buttons = []
    if page > 0:
        buttons.append(InlineKeyboardButton(text="🔙 Назад", callback_data=f"history:page:{page - 1}:{token}"))
    if (page + 1) * PAGE_SIZE < total:
        buttons.append(InlineKeyboardButton(text="Далее", callback_data=f"history:page:{page + 1}:{token}"))
    rows = [buttons] if buttons else []
    rows.append([
        InlineKeyboardButton(text="Фильтровать", callback_data=f"history:filter:{token}"),
        InlineKeyboardButton(text="Сбросить фильтр", callback_data=f"history:reset:{token}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def category_controls(token: str) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="Все категории", callback_data=f"history:category:all:{token}")]]
    rows.extend([[InlineKeyboardButton(text=label, callback_data=f"history:category:{category.value}:{token}")]
                 for category, label in CATEGORY_LABELS.items()])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def show(message: Message, user_id: int, state: FSMContext, trips, operations,
               page: int = 0, restore_menu: bool = False) -> None:
    trip_id = await trips.active_id(user_id)
    if trip_id is None:
        await state.clear()
        await message.answer("Сначала выберите активную поездку.", reply_markup=main_menu())
        return
    data = await state.get_data()
    token = data.get("history_token") or uuid4().hex[:12]
    await state.update_data(history_token=token, history_trip_id=trip_id)
    records = await operations.history(user_id, trip_id,
        date.fromisoformat(data["history_start"]) if data.get("history_start") else None,
        date.fromisoformat(data["history_end"]) if data.get("history_end") else None,
        ExpenseCategory(data["history_category"]) if data.get("history_category") else None)
    plan = await trips.get(user_id, trip_id)
    page = min(page, (len(records) - 1) // PAGE_SIZE) if records else 0
    selected = records[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    category_name = CATEGORY_LABELS[ExpenseCategory(data["history_category"])] if data.get("history_category") else "все"
    filters = (f"Период: {format_date(date.fromisoformat(data['history_start'])) if data.get('history_start') else 'без ограничения'}"
               f" - {format_date(date.fromisoformat(data['history_end'])) if data.get('history_end') else 'без ограничения'}\n"
               f"Категория: {category_name}")
    if restore_menu:
        await message.answer("📋 История операций открыта.", reply_markup=main_menu())
    await message.answer((f"<b>📋 История операций</b>\nСтраница {page + 1}.\n\n" if selected else "<b>📋 История операций</b>\n\nОпераций нет.\n") + filters,
                         reply_markup=history_controls(page, len(records), token), parse_mode="HTML")
    for item in selected:
        label = CATEGORY_LABELS[item.category] if item.category else "Пополнение"
        await message.answer(
            f"<b>#{item.id} {safe(label)}</b>\nДата операции: {format_date(item.operation_date)}\n\n"
            f"<b>{money(item.amount, item.currency)} → {money(item.budget_amount, plan.currency)}</b>\n"
            f"Курс: 1 {item.currency} = {format_rate(item.rate)} {plan.currency}\n"
            f"Источник курса: {safe(item.rate_source)}\n"
            f"Дата курса: {format_date(item.rate_date) if item.rate_date else 'не указана (ручной ввод)' if item.rate_source == 'ручной' else 'не указана'}\n"
            f"Описание: {safe(item.description) or 'не указано'}",
            reply_markup=operation_actions(item.id) if item.kind == "expense" else None, parse_mode="HTML")


@router.message(Command("history"))
@router.message(F.text == "📋 История операций")
async def history(message: Message, state: FSMContext, trips, operations) -> None:
    await state.clear()
    await show(message, message.from_user.id, state, trips, operations, restore_menu=True)


@router.callback_query(F.data.startswith("history:page:"))
async def page(callback: CallbackQuery, state: FSMContext, trips, operations) -> None:
    try:
        _, _, raw_page, token = callback.data.split(":")
        data = await state.get_data()
        if (await state.get_state() is not None or token != data.get("history_token")
                or data.get("history_trip_id") != await trips.active_id(callback.from_user.id)):
            raise ValueError
        number = int(raw_page)
        if number < 0 or number > 10000:
            raise ValueError
        await show(callback.message, callback.from_user.id, state, trips, operations, number)
    except (ValueError, LookupError):
        await callback.answer("Страница недоступна", show_alert=True)
        return
    await callback.answer()


@router.callback_query(F.data.startswith("history:filter"))
async def filter_start(callback: CallbackQuery, state: FSMContext, trips) -> None:
    if (await state.get_state() is not None
            or callback.data.rsplit(":", 1)[1] != (await state.get_data()).get("history_token")
            or (await state.get_data()).get("history_trip_id") != await trips.active_id(callback.from_user.id)):
        await callback.answer("Кнопка устарела", show_alert=True)
        return
    await state.set_state(HistoryFlow.start)
    await callback.message.answer(f"📅 Дата начала: {DATE_HINT}. Нажмите Без ограничения для пропуска.",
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
    await message.answer(f"📅 Дата окончания: {DATE_HINT}. Нажмите Без ограничения для пропуска.",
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
    await message.answer("Выберите категорию или все категории.", reply_markup=controls())
    token = (await state.get_data())["history_token"]
    await message.answer("Категории:", reply_markup=category_controls(token))


@router.message(HistoryFlow.category)
async def category(message: Message, state: FSMContext, trips, operations) -> None:
    try:
        value = None if message.text in ("-", "Все категории") else ExpenseCategory(message.text or "").value
    except ValueError:
        token = (await state.get_data())["history_token"]
        await message.answer("Выберите категорию кнопкой или отправьте '-' для всех.", reply_markup=category_controls(token))
        return
    await state.update_data(history_category=value)
    await state.set_state(None)
    await state.update_data(history_token=uuid4().hex[:12])
    await show(message, message.from_user.id, state, trips, operations, restore_menu=True)


@router.callback_query(F.data.startswith("history:category:"))
async def category_button(callback: CallbackQuery, state: FSMContext, trips, operations) -> None:
    if await state.get_state() != HistoryFlow.category.state:
        await callback.answer("Диалог устарел", show_alert=True)
        return
    parts = callback.data.split(":")
    if len(parts) != 4:
        await callback.answer("Кнопка устарела", show_alert=True)
        return
    _, _, raw, token = parts
    if token != (await state.get_data()).get("history_token"):
        await callback.answer("Кнопка устарела", show_alert=True)
        return
    try:
        value = None if raw == "all" else ExpenseCategory(raw).value
    except ValueError:
        await callback.answer("Категория недоступна", show_alert=True)
        return
    await state.update_data(history_category=value)
    await state.set_state(None)
    await state.update_data(history_token=uuid4().hex[:12])
    await show(callback.message, callback.from_user.id, state, trips, operations, restore_menu=True)
    await callback.answer()


@router.callback_query(F.data.startswith("history:reset"))
async def reset_filter(callback: CallbackQuery, state: FSMContext, trips, operations) -> None:
    if (await state.get_state() is not None
            or callback.data.rsplit(":", 1)[1] != (await state.get_data()).get("history_token")
            or (await state.get_data()).get("history_trip_id") != await trips.active_id(callback.from_user.id)):
        await callback.answer("Кнопка устарела", show_alert=True)
        return
    await state.clear()
    await show(callback.message, callback.from_user.id, state, trips, operations, restore_menu=True)
    await callback.answer()
