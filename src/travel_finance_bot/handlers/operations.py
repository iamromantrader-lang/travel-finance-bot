"""Пошаговое добавление, изменение и удаление финансовых операций."""

from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from travel_finance_bot.api.currency import CurrencyError
from travel_finance_bot.keyboards.menu import confirmation, controls, main_menu
from travel_finance_bot.presenters.finance import money, safe
from travel_finance_bot.services.budget.models import CATEGORY_LABELS, ExpenseCategory
from travel_finance_bot.services.converter import currency_code
from travel_finance_bot.states.dialogs import OperationFlow

router = Router()


def category_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=label, callback_data=f"expense:category:{category.value}")]
        for category, label in CATEGORY_LABELS.items()])


async def start_operation(message: Message, state: FSMContext, trips, kind: str) -> None:
    trip_id = await trips.active_id(message.from_user.id)
    if trip_id is None:
        await message.answer("Сначала выберите активную поездку.", reply_markup=main_menu())
        return
    await state.clear()
    await state.update_data(kind=kind, trip_id=trip_id, request_id=uuid4().hex)
    if kind == "expense":
        await state.set_state(OperationFlow.category)
        await message.answer("Выберите категорию расхода.", reply_markup=category_keyboard())
    else:
        await state.set_state(OperationFlow.amount)
        await message.answer("Введите сумму пополнения.", reply_markup=controls())


@router.message(Command("expense"))
@router.message(F.text == "🛒 Добавить расход")
async def start_expense(message: Message, state: FSMContext, trips) -> None:
    await start_operation(message, state, trips, "expense")


@router.message(F.text == "➕ Пополнить бюджет")
async def start_topup(message: Message, state: FSMContext, trips) -> None:
    await start_operation(message, state, trips, "topup")


@router.callback_query(F.data.startswith("expense:category:"))
async def choose_category(callback: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != OperationFlow.category.state:
        await callback.answer("Диалог устарел", show_alert=True)
        return
    try:
        category = ExpenseCategory(callback.data.rsplit(":", 1)[1])
    except ValueError:
        await callback.answer("Категория недоступна", show_alert=True)
        return
    await state.update_data(category=category.value)
    await state.set_state(OperationFlow.amount)
    await callback.message.answer("Введите сумму расхода.", reply_markup=controls())
    await callback.answer()


@router.message(OperationFlow.amount)
async def amount(message: Message, state: FSMContext) -> None:
    try:
        if len(message.text or "") > 100:
            raise ValueError("Сумма слишком длинная")
        value = Decimal((message.text or "").replace(",", "."))
        if not value.is_finite() or value < 0:
            raise ValueError
    except (InvalidOperation, ValueError):
        await message.answer("Введите неотрицательную сумму.")
        return
    await state.update_data(amount=str(value))
    await state.set_state(OperationFlow.currency)
    await message.answer("Валюта суммы, например USD?")


@router.message(OperationFlow.currency)
async def currency(message: Message, state: FSMContext) -> None:
    try:
        code = currency_code(message.text or "")
    except ValueError:
        await message.answer("Введите трёхбуквенный код валюты.")
        return
    await state.update_data(currency=code)
    await state.set_state(OperationFlow.operation_date)
    await message.answer("Дата операции в формате ГГГГ-ММ-ДД?")


@router.message(OperationFlow.operation_date)
async def operation_date(message: Message, state: FSMContext) -> None:
    try:
        value = date.fromisoformat(message.text or "")
    except ValueError:
        await message.answer("Введите дату в формате ГГГГ-ММ-ДД.")
        return
    await state.update_data(operation_date=value.isoformat())
    await state.set_state(OperationFlow.description)
    await message.answer("Описание операции? Отправьте '-' для пустого описания.")


@router.message(OperationFlow.description)
async def description(message: Message, state: FSMContext) -> None:
    await state.update_data(description="" if message.text == "-" else (message.text or "")[:500])
    await state.set_state(OperationFlow.manual_rate)
    await message.answer("Ручной курс к валюте бюджета? Отправьте '-' для доступного курса.")


@router.message(OperationFlow.manual_rate)
async def manual_rate(message: Message, state: FSMContext, trips, rate_provider) -> None:
    try:
        value = None if message.text == "-" else Decimal((message.text or "").replace(",", "."))
        if value is not None and (not value.is_finite() or value <= 0):
            raise ValueError
    except (InvalidOperation, ValueError):
        await message.answer("Введите положительный курс или '-'.")
        return
    data = await state.get_data()
    plan = await trips.get(message.from_user.id, data["trip_id"])
    warning = ""
    if value is None and data["currency"] != plan.currency:
        try:
            snapshot = await rate_provider.get_rates("USD")
        except CurrencyError:
            await message.answer("Курс недоступен. Введите ручной курс или отмените ввод.")
            return
        if snapshot.stale:
            stamp = snapshot.as_of or snapshot.retrieved_at
            warning = f"\nВнимание: устаревший курс от {stamp.isoformat() if stamp else 'неизвестной даты'}."
    await state.update_data(manual_rate=str(value) if value is not None else None)
    await state.set_state(OperationFlow.confirm)
    await message.answer(
        f"Подтвердите операцию: {money(Decimal(data['amount']), data['currency'])}\n"
        f"Курс к {plan.currency}: {value if value is not None else 'доступный курс'}\n"
        f"Описание: {safe(data['description'])}{warning}", reply_markup=confirmation("op:confirm"), parse_mode="HTML")


@router.callback_query(F.data.startswith("op:confirm:"))
async def confirm_operation(callback: CallbackQuery, state: FSMContext, operations, trips, finance) -> None:
    if await state.get_state() != OperationFlow.confirm.state:
        await callback.answer("Подтверждение устарело", show_alert=True)
        return
    if callback.data.endswith(":no"):
        await state.clear()
        await callback.message.answer("Операция отменена.", reply_markup=main_menu())
        await callback.answer()
        return
    data = await state.get_data()
    try:
        if data.get("edit_id"):
            record = await operations.edit_expense(
                callback.from_user.id, data["edit_id"], Decimal(data["amount"]),
                date.fromisoformat(data["operation_date"]), data["description"],
                ExpenseCategory(data["category"]), currency=data["currency"],
                manual_rate=Decimal(data["manual_rate"]) if data["manual_rate"] else None)
        else:
            record = await operations.add(
                callback.from_user.id, data["trip_id"], data["kind"], Decimal(data["amount"]),
                data["currency"], date.fromisoformat(data["operation_date"]), data["description"],
                ExpenseCategory(data["category"]) if data.get("category") else None,
                Decimal(data["manual_rate"]) if data["manual_rate"] else None,
                request_id=data["request_id"])
        summary = await finance.summarize(callback.from_user.id, record.trip_id)
        plan = await trips.get(callback.from_user.id, record.trip_id)
    except (ValueError, LookupError) as exc:
        await callback.message.answer(f"Операция не сохранена: {safe(str(exc))}", parse_mode="HTML")
        await callback.answer()
        return
    await state.clear()
    warning = "\nВнимание: использован устаревший курс." if record.rate_source == "устаревший курс" else ""
    await callback.message.answer(f"Операция #{record.id} сохранена.\nОстаток: {money(summary.balance, plan.currency)}{warning}",
                                  reply_markup=main_menu())
    await callback.answer()


@router.callback_query(F.data.startswith("op:delete:"))
async def ask_delete(callback: CallbackQuery, state: FSMContext, operations) -> None:
    try:
        operation_id = int(callback.data.rsplit(":", 1)[1])
        record = await operations.repo.get(callback.from_user.id, operation_id)
        if record is None or record.kind != "expense":
            raise LookupError
    except (ValueError, LookupError):
        await callback.answer("Расход недоступен", show_alert=True)
        return
    await state.update_data(pending_delete=operation_id)
    await callback.message.answer("Удалить расход?", reply_markup=confirmation(f"op:deleteok:{operation_id}"))
    await callback.answer()


@router.callback_query(F.data.startswith("op:deleteok:"))
async def delete(callback: CallbackQuery, state: FSMContext, operations) -> None:
    try:
        _, _, raw_id, choice = callback.data.split(":")
        pending = (await state.get_data()).get("pending_delete")
        if pending != int(raw_id):
            raise LookupError
        await state.update_data(pending_delete=None)
        if choice == "yes":
            await operations.delete_expense(callback.from_user.id, int(raw_id))
            await callback.message.answer("Расход удалён.")
    except (ValueError, LookupError):
        await callback.answer("Расход уже удалён или недоступен", show_alert=True)
        return
    await callback.answer()


@router.callback_query(F.data.startswith("op:edit:"))
async def edit(callback: CallbackQuery, state: FSMContext, operations) -> None:
    try:
        operation_id = int(callback.data.rsplit(":", 1)[1])
        record = await operations.repo.get(callback.from_user.id, operation_id)
        if record is None or record.kind != "expense":
            raise LookupError
    except (ValueError, LookupError):
        await callback.answer("Расход недоступен", show_alert=True)
        return
    await state.clear()
    await state.update_data(edit_id=operation_id, trip_id=record.trip_id, kind="expense",
                            request_id=uuid4().hex)
    await state.set_state(OperationFlow.category)
    await callback.message.answer("Выберите категорию. Параметры расхода будут введены заново.",
                                  reply_markup=category_keyboard())
    await callback.answer()
