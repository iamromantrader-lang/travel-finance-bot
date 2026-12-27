"""Выбор валюты расхода и пополнения перед вводом суммы."""

from datetime import date
from decimal import Decimal

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from travel_finance_bot.keyboards.currency import COMMON_CURRENCIES, change_currency, currency_choices
from travel_finance_bot.keyboards.menu import controls
from travel_finance_bot.presenters.dates import DATE_HINT, format_date
from travel_finance_bot.presenters.finance import money
from travel_finance_bot.services.converter import currency_code
from travel_finance_bot.states.dialogs import OperationFlow

router = Router()


async def ask_amount(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    title = "🛒 Сумма расхода" if data["kind"] == "expense" else "💵 Сумма пополнения"
    current = (f" Текущая: {money(Decimal(data['amount']), data['original_currency'])}."
               if data.get("edit_id") else "")
    hint = " Отправьте '-' для прежнего числового значения." if data.get("edit_id") else ""
    await message.answer(f"{title}: введите сумму в {data['currency']}.{current}{hint}",
                         reply_markup=controls())
    await message.answer("При необходимости выберите другую валюту.", reply_markup=change_currency())


async def ask_operation_date(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    current = f" Текущая: {format_date(date.fromisoformat(data['operation_date']))}." if data.get("edit_id") else ""
    hint = " Отправьте '-' для прежней даты." if data.get("edit_id") else ""
    await message.answer(f"📅 Дата операции: {DATE_HINT}.{current} Можно нажать Сегодня.{hint}",
                         reply_markup=controls("Сегодня"))


@router.callback_query(F.data == "operation:currency:open")
async def open_currency_choice(callback: CallbackQuery, state: FSMContext, trips) -> None:
    if await state.get_state() != OperationFlow.amount.state:
        await callback.answer("Выбор уже завершён", show_alert=True)
        return
    data = await state.get_data()
    try:
        plan = await trips.get(callback.from_user.id, data["trip_id"])
    except LookupError:
        await callback.answer("Путешествие недоступно", show_alert=True)
        return
    await state.set_state(OperationFlow.currency)
    await callback.message.answer("Выберите валюту операции:",
                                  reply_markup=currency_choices("operation:currency", plan.destination_currency))
    await callback.answer()


@router.callback_query(F.data.startswith("operation:currency:"))
async def choose_operation_currency(callback: CallbackQuery, state: FSMContext, trips) -> None:
    if await state.get_state() != OperationFlow.currency.state:
        await callback.answer("Выбор уже завершён", show_alert=True)
        return
    choice = callback.data.rsplit(":", 1)[1]
    if choice == "other":
        await state.update_data(operation_manual_currency=True)
        await callback.message.answer("Введите трёхбуквенный код валюты.", reply_markup=controls())
    else:
        data = await state.get_data()
        try:
            plan = await trips.get(callback.from_user.id, data["trip_id"])
        except LookupError:
            await callback.answer("Путешествие недоступно", show_alert=True)
            return
        if choice not in {code for _, code in COMMON_CURRENCIES} | {plan.destination_currency}:
            await callback.answer("Валюта недоступна", show_alert=True)
            return
        try:
            code = currency_code(choice)
        except ValueError:
            await callback.answer("Валюта недоступна", show_alert=True)
            return
        await state.update_data(currency=code, operation_manual_currency=False)
        await state.set_state(OperationFlow.amount)
        await ask_amount(callback.message, state)
    await callback.answer()
