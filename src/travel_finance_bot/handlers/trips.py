"""Диалог создания и изменения путешествий."""

from dataclasses import replace
from datetime import date
from decimal import Decimal, InvalidOperation

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from travel_finance_bot.keyboards.menu import confirmation, controls, main_menu, trip_actions
from travel_finance_bot.presenters.dates import DATE_HINT, format_date, parse_date
from travel_finance_bot.presenters.finance import money, safe
from travel_finance_bot.services.budget import BudgetPlan
from travel_finance_bot.services.converter import currency_code
from travel_finance_bot.states.dialogs import TripFlow

router = Router()


@router.message(Command("trips"))
@router.message(F.text == "✈️ Мои путешествия")
async def list_trips(message: Message, state: FSMContext, trips) -> None:
    await state.clear()
    items = await trips.list(message.from_user.id)
    active_id = await trips.active_id(message.from_user.id)
    await message.answer("<b>✈️ Мои путешествия</b>" if items else "<b>✈️ Мои путешествия</b>\n\nПутешествий пока нет.",
                         reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                             InlineKeyboardButton(text="Создать путешествие", callback_data="trip:new")]]), parse_mode="HTML")
    for trip_id, plan in items[:20]:
        duration = (plan.end_date - plan.start_date).days + 1
        text = (f"<b>{safe(plan.name)}</b> {'(активное)' if trip_id == active_id else ''}\n"
                f"Страна: {safe(plan.destination_country)}\n"
                f"Даты: {format_date(plan.start_date)} - {format_date(plan.end_date)}\n"
                f"Продолжительность: {duration} дн.\n"
                f"Путешественников: {plan.travelers}\n"
                f"Начальный бюджет: <b>{money(plan.total, plan.currency)}</b>\n"
                f"Валюта назначения: {safe(plan.destination_currency)}")
        await message.answer(text,
                             reply_markup=trip_actions(trip_id), parse_mode="HTML")


@router.callback_query(F.data == "trip:new")
async def create(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(TripFlow.name)
    await callback.message.answer("Название путешествия?", reply_markup=controls())
    await callback.answer()


@router.message(TripFlow.name)
async def name(message: Message, state: FSMContext) -> None:
    if not (message.text or "").strip() or len(message.text.strip()) > 100:
        await message.answer("Введите название длиной до 100 символов.")
        return
    await state.update_data(name=message.text.strip())
    await state.set_state(TripFlow.country)
    await message.answer("Страна назначения?")


@router.message(TripFlow.country)
async def country(message: Message, state: FSMContext) -> None:
    if not (message.text or "").strip() or len(message.text.strip()) > 100:
        await message.answer("Введите страну длиной до 100 символов.")
        return
    await state.update_data(country=message.text.strip())
    await state.set_state(TripFlow.start)
    await message.answer(f"📅 Дата начала: {DATE_HINT}.")


@router.message(TripFlow.start)
async def start_date(message: Message, state: FSMContext) -> None:
    try:
        value = parse_date(message.text or "")
    except ValueError:
        await message.answer(f"Введите дату: {DATE_HINT}.")
        return
    await state.update_data(start=value.isoformat())
    await state.set_state(TripFlow.end)
    await message.answer(f"📅 Дата окончания: {DATE_HINT}.")


@router.message(TripFlow.end)
async def end_date(message: Message, state: FSMContext) -> None:
    try:
        value = parse_date(message.text or "")
        if value < date.fromisoformat((await state.get_data())["start"]):
            raise ValueError
    except ValueError:
        await message.answer(f"Дата окончания должна быть не раньше начала. Введите дату: {DATE_HINT}.")
        return
    await state.update_data(end=value.isoformat())
    await state.set_state(TripFlow.travelers)
    await message.answer("Количество путешественников?")


@router.message(TripFlow.travelers)
async def travelers(message: Message, state: FSMContext) -> None:
    try:
        count = int(message.text or "")
        if count <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Введите положительное целое число.")
        return
    await state.update_data(travelers=count)
    await state.set_state(TripFlow.total)
    await message.answer("Общий бюджет?")


@router.message(TripFlow.total)
async def total(message: Message, state: FSMContext, trips) -> None:
    try:
        if len(message.text or "") > 100:
            raise ValueError("Сумма слишком длинная")
        value = Decimal((message.text or "").replace(",", "."))
        if not value.is_finite() or value < 0:
            raise ValueError
    except (InvalidOperation, ValueError):
        await message.answer("Введите неотрицательную сумму.")
        return
    await state.update_data(total=str(value))
    await state.set_state(TripFlow.currency)
    preferred = await trips.preferred_currency(message.from_user.id) or "USD"
    await message.answer(f"Валюта бюджета (по умолчанию {preferred}). Отправьте '-' для выбора по умолчанию или введите другой код.")


@router.message(TripFlow.currency)
async def currency(message: Message, state: FSMContext, trips) -> None:
    try:
        preferred = await trips.preferred_currency(message.from_user.id)
        value = currency_code(preferred or "USD") if message.text == "-" else currency_code(message.text or "")
    except ValueError:
        await message.answer("Введите трёхбуквенный код валюты.")
        return
    await state.update_data(currency=value)
    await state.set_state(TripFlow.destination_currency)
    await message.answer("Валюта страны назначения?")


@router.message(TripFlow.destination_currency)
async def destination_currency(message: Message, state: FSMContext) -> None:
    try:
        value = currency_code(message.text or "")
    except ValueError:
        await message.answer("Введите трёхбуквенный код валюты.")
        return
    await state.update_data(destination_currency=value)
    await state.set_state(TripFlow.confirm)
    data = await state.get_data()
    await message.answer(f"Сохранить поездку {safe(data['name'])} с бюджетом {money(Decimal(data['total']), data['currency'])}\n"
                         f"Даты: {format_date(date.fromisoformat(data['start']))} - {format_date(date.fromisoformat(data['end']))}?",
                         reply_markup=confirmation("trip:confirm"), parse_mode="HTML")


@router.callback_query(F.data.startswith("trip:confirm:"))
async def confirm_trip(callback: CallbackQuery, state: FSMContext, trips) -> None:
    if await state.get_state() != TripFlow.confirm.state:
        await callback.answer("Подтверждение устарело", show_alert=True)
        return
    if callback.data.endswith(":no"):
        await state.clear()
        await callback.message.answer("🚫 Создание отменено.", reply_markup=main_menu())
        await callback.answer()
        return
    data = await state.get_data()
    plan = BudgetPlan(data["name"], data["country"], date.fromisoformat(data["start"]),
                      date.fromisoformat(data["end"]), data["travelers"], Decimal(data["total"]),
                      data["currency"], data["destination_currency"])
    try:
        if data.get("edit_id"):
            previous = await trips.get(callback.from_user.id, data["edit_id"])
            plan = replace(plan, allocations=previous.allocations, reserve=previous.reserve)
            await trips.update(callback.from_user.id, data["edit_id"], plan)
            trip_id = data["edit_id"]
        else:
            trip_id = await trips.create(callback.from_user.id, plan)
    except (ValueError, LookupError) as exc:
        await callback.message.answer(f"Не удалось сохранить: {safe(str(exc))}", parse_mode="HTML")
        await callback.answer()
        return
    await state.clear()
    await callback.message.answer(f"✅ Путешествие #{trip_id} сохранено.", reply_markup=main_menu())
    await callback.answer()


@router.callback_query(F.data.startswith("trip:select:"))
async def select_trip(callback: CallbackQuery, trips) -> None:
    try:
        trip_id = int(callback.data.rsplit(":", 1)[1])
        await trips.select_active(callback.from_user.id, trip_id)
    except (ValueError, LookupError):
        await callback.answer("Поездка недоступна", show_alert=True)
        return
    await callback.message.answer("✅ Активная поездка выбрана.")
    await callback.answer()


@router.callback_query(F.data.startswith("trip:archive:"))
async def ask_archive(callback: CallbackQuery, state: FSMContext, trips) -> None:
    try:
        trip_id = int(callback.data.rsplit(":", 1)[1])
        await trips.get(callback.from_user.id, trip_id)
    except (ValueError, LookupError):
        await callback.answer("Поездка недоступна", show_alert=True)
        return
    await state.update_data(pending_archive=trip_id)
    await callback.message.answer("🗑️ Архивировать поездку? История сохранится.",
                                  reply_markup=confirmation(f"trip:archiveok:{trip_id}"))
    await callback.answer()


@router.callback_query(F.data.startswith("trip:archiveok:"))
async def archive_trip(callback: CallbackQuery, state: FSMContext, trips) -> None:
    try:
        _, _, raw_id, choice = callback.data.split(":")
        pending = (await state.get_data()).get("pending_archive")
        if pending != int(raw_id):
            raise LookupError
        await state.update_data(pending_archive=None)
        if choice == "yes":
            await trips.archive(callback.from_user.id, int(raw_id))
            await callback.message.answer("✅ Поездка архивирована.")
    except (ValueError, LookupError):
        await callback.answer("Поездка недоступна", show_alert=True)
        return
    await callback.answer()


@router.callback_query(F.data.startswith("trip:edit:"))
async def edit_trip(callback: CallbackQuery, state: FSMContext, trips) -> None:
    try:
        trip_id = int(callback.data.rsplit(":", 1)[1])
        await trips.get(callback.from_user.id, trip_id)
    except (ValueError, LookupError):
        await callback.answer("Поездка недоступна", show_alert=True)
        return
    await state.clear()
    await state.update_data(edit_id=trip_id)
    await state.set_state(TripFlow.name)
    await callback.message.answer("Введите новое название. Параметры будут введены заново.", reply_markup=controls())
    await callback.answer()
