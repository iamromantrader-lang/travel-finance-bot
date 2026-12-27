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
from travel_finance_bot.presenters.dates import DATE_HINT, format_date, parse_date
from travel_finance_bot.presenters.finance import money, safe
from travel_finance_bot.presenters.operations import confirmation_text
from travel_finance_bot.services.budget.models import CATEGORY_LABELS, ExpenseCategory
from travel_finance_bot.services.converter import currency_code
from travel_finance_bot.services.operations import QuoteExpiredError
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
    plan = await trips.get(message.from_user.id, trip_id)
    if kind == "expense":
        await state.set_state(OperationFlow.category)
        await message.answer("<b>🛒 Добавление расходов</b>\n\nВыберите категорию расхода.", reply_markup=controls(), parse_mode="HTML")
        await message.answer("Категории расходов:", reply_markup=category_keyboard())
    else:
        await state.set_state(OperationFlow.amount)
        await message.answer(f"<b>💵 Пополнение бюджета</b>\n\nВведите сумму пополнения. Валюта бюджета: {plan.currency}.", reply_markup=controls(), parse_mode="HTML")


@router.message(Command("expense"))
@router.message(F.text == "🛒 Добавить расход")
async def start_expense(message: Message, state: FSMContext, trips) -> None:
    await start_operation(message, state, trips, "expense")


@router.message(F.text == "💵 Пополнить бюджет")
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
    data = await state.get_data()
    current = f" Текущая: {money(Decimal(data['amount']), data['currency'])}." if data.get("edit_id") else ""
    hint = " Отправьте '-' для прежней суммы." if data.get("edit_id") else ""
    await callback.message.answer(f"Введите сумму расхода.{current}{hint}",
                                  reply_markup=controls())
    await callback.answer()


@router.message(OperationFlow.amount)
async def amount(message: Message, state: FSMContext) -> None:
    try:
        if len(message.text or "") > 100:
            raise ValueError("Сумма слишком длинная")
        data = await state.get_data()
        raw = data.get("amount") if message.text == "-" and data.get("edit_id") else message.text
        value = Decimal((raw or "").replace(",", "."))
        if not value.is_finite() or value < 0:
            raise ValueError
    except (InvalidOperation, ValueError):
        await message.answer("Введите неотрицательную сумму.")
        return
    await state.update_data(amount=str(value))
    await state.set_state(OperationFlow.currency)
    current = f" Текущая: {data['currency']}." if data.get("edit_id") else ""
    hint = " Отправьте '-' для прежней валюты." if data.get("edit_id") else ""
    await message.answer(f"Валюта суммы, например USD?{current}{hint}")


@router.message(OperationFlow.currency)
async def currency(message: Message, state: FSMContext) -> None:
    try:
        data = await state.get_data()
        raw = data.get("currency") if message.text == "-" and data.get("edit_id") else message.text
        code = currency_code(raw or "")
    except ValueError:
        await message.answer("Введите трёхбуквенный код валюты.")
        return
    await state.update_data(currency=code)
    await state.set_state(OperationFlow.operation_date)
    current = f" Текущая: {format_date(date.fromisoformat(data['operation_date']))}." if data.get("edit_id") else ""
    hint = " Отправьте '-' для прежней даты." if data.get("edit_id") else ""
    await message.answer(f"📅 Дата операции: {DATE_HINT}.{current} Можно нажать Сегодня.{hint}",
                         reply_markup=controls("Сегодня"))


@router.message(OperationFlow.operation_date)
async def operation_date(message: Message, state: FSMContext) -> None:
    try:
        data = await state.get_data()
        raw = data.get("operation_date") if message.text == "-" and data.get("edit_id") else message.text
        value = date.today() if raw == "Сегодня" else parse_date(raw or "")
    except ValueError:
        await message.answer(f"Введите дату: {DATE_HINT}.")
        return
    await state.update_data(operation_date=value.isoformat())
    await state.set_state(OperationFlow.description)
    current = f" Текущее: {safe(data['description']) or 'не указано'}." if data.get("edit_id") else ""
    hint = " Отправьте '-' для прежнего описания." if data.get("edit_id") else ""
    await message.answer("Описание операции?" + current + " Нажмите Пропустить описание для пустого текста." + hint,
                         parse_mode="HTML",
                         reply_markup=controls("Пропустить описание"))


@router.message(OperationFlow.description)
async def description(message: Message, state: FSMContext, trips, operations) -> None:
    data = await state.get_data()
    if message.text == "-" and data.get("edit_id"):
        value = data["description"]
    else:
        value = "" if message.text in ("-", "Пропустить описание") else (message.text or "")[:500]
    await state.update_data(description=value)
    plan = await trips.get(message.from_user.id, data["trip_id"])
    if data["currency"] == plan.currency:
        await prepare_confirmation(message, state, operations, trips, None)
        return
    await state.set_state(OperationFlow.manual_rate)
    await message.answer(
        f"Курс: сколько {plan.currency} соответствует 1 {data['currency']}?\n"
        "Выберите доступный курс или введите положительное число вручную. "
        "Для прошлой или будущей операции доступный курс не является курсом на дату операции.",
        reply_markup=controls("Использовать доступный курс", "Ввести курс вручную"))


async def prepare_confirmation(message: Message, state: FSMContext, operations, trips,
                               value: Decimal | None, user_id: int | None = None) -> None:
    data = await state.get_data()
    user_id = user_id or message.from_user.id
    try:
        quote = await operations.preview(user_id, data["trip_id"], Decimal(data["amount"]),
                                         data["currency"], value, data.get("edit_id"))
        plan = await trips.get(user_id, data["trip_id"])
    except LookupError:
        await state.clear()
        await message.answer("Путешествие или расход недоступны. Выберите операцию заново.", reply_markup=main_menu())
        return
    except (CurrencyError, ValueError) as exc:
        plan = await trips.get(user_id, data["trip_id"])
        if data["currency"] == plan.currency:
            await state.set_state(OperationFlow.amount)
            await message.answer(f"Не удалось рассчитать сумму: {safe(str(exc))}. Повторите ввод суммы.",
                                 reply_markup=controls(), parse_mode="HTML")
        else:
            await state.set_state(OperationFlow.manual_rate)
            await message.answer(f"Курс недоступен: {safe(str(exc))}. Введите курс вручную или повторите выбор.",
                                 reply_markup=controls("Использовать доступный курс", "Ввести курс вручную"),
                                 parse_mode="HTML")
        return
    await state.update_data(manual_rate=str(value) if value is not None else None, quote=quote)
    await state.set_state(OperationFlow.confirm)
    await message.answer("Проверьте данные и выберите действие.", reply_markup=controls())
    await message.answer(confirmation_text(data, plan.name, quote),
                         reply_markup=confirmation("op:confirm", back=True), parse_mode="HTML")


@router.message(OperationFlow.manual_rate)
async def manual_rate(message: Message, state: FSMContext, trips, operations) -> None:
    if message.text == "Ввести курс вручную":
        data = await state.get_data()
        plan = await trips.get(message.from_user.id, data["trip_id"])
        await message.answer(f"Введите курс: сколько {plan.currency} соответствует 1 {data['currency']}.")
        return
    try:
        value = None if message.text in ("-", "Использовать доступный курс") else Decimal((message.text or "").replace(",", "."))
        if value is not None and (not value.is_finite() or value <= 0):
            raise ValueError
    except (InvalidOperation, ValueError):
        await message.answer("Введите положительный курс или нажмите Использовать доступный курс.")
        return
    await prepare_confirmation(message, state, operations, trips, value)


@router.callback_query(F.data.startswith("op:confirm:"))
async def confirm_operation(callback: CallbackQuery, state: FSMContext, operations, trips, finance) -> None:
    if await state.get_state() != OperationFlow.confirm.state:
        await callback.answer("Подтверждение устарело", show_alert=True)
        return
    if callback.data.endswith(":no"):
        await state.clear()
        await callback.message.answer("🚫 Операция отменена.", reply_markup=main_menu())
        await callback.answer()
        return
    if callback.data.endswith(":back"):
        try:
            plan = await trips.get(callback.from_user.id, (await state.get_data())["trip_id"])
        except LookupError:
            await state.clear()
            await callback.message.answer("Путешествие недоступно. Вернитесь в главное меню.",
                                          reply_markup=main_menu())
            await callback.answer()
            return
        if (await state.get_data())["currency"] == plan.currency:
            await state.set_state(OperationFlow.description)
            await callback.message.answer("Измените описание или отправьте '-' для прежнего.",
                                          reply_markup=controls("Пропустить описание"))
        else:
            await state.set_state(OperationFlow.manual_rate)
            await callback.message.answer("Выберите доступный курс или введите ручной курс.",
                                          reply_markup=controls("Использовать доступный курс", "Ввести курс вручную"))
        await callback.answer()
        return
    if callback.data != "op:confirm:yes":
        await callback.answer("Подтверждение недоступно", show_alert=True)
        return
    data = await state.get_data()
    try:
        if data.get("edit_id"):
            record = await operations.edit_expense(
                callback.from_user.id, data["edit_id"], Decimal(data["amount"]),
                date.fromisoformat(data["operation_date"]), data["description"],
                ExpenseCategory(data["category"]), currency=data["currency"],
                manual_rate=Decimal(data["manual_rate"]) if data["manual_rate"] else None,
                quote=data["quote"])
        else:
            record = await operations.add(
                callback.from_user.id, data["trip_id"], data["kind"], Decimal(data["amount"]),
                data["currency"], date.fromisoformat(data["operation_date"]), data["description"],
                ExpenseCategory(data["category"]) if data.get("category") else None,
                Decimal(data["manual_rate"]) if data["manual_rate"] else None,
                request_id=data["request_id"], quote=data["quote"])
        summary = await finance.summarize(callback.from_user.id, record.trip_id)
        plan = await trips.get(callback.from_user.id, record.trip_id)
    except QuoteExpiredError:
        await callback.message.answer("Срок действия курса истёк. Показываю новый расчёт для подтверждения.")
        await prepare_confirmation(callback.message, state, operations, trips,
                                   Decimal(data["manual_rate"]) if data["manual_rate"] else None,
                                   callback.from_user.id)
        await callback.answer()
        return
    except (ValueError, LookupError) as exc:
        await callback.message.answer(f"❌ Операция не сохранена: {safe(str(exc))}", parse_mode="HTML")
        await callback.answer()
        return
    await state.clear()
    warning = "\n⚠️ Использован устаревший курс." if "устаревший курс" in record.rate_source else ""
    await callback.message.answer(f"✅ Операция #{record.id} сохранена.\nОстаток: <b>{money(summary.balance, plan.currency)}</b>{warning}",
                                  reply_markup=main_menu(), parse_mode="HTML")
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
                            request_id=uuid4().hex, category=record.category.value,
                            amount=str(record.amount), currency=record.currency,
                            operation_date=record.operation_date.isoformat(),
                            description=record.description)
    await state.set_state(OperationFlow.category)
    await callback.message.answer(f"✏️ Текущая категория: {CATEGORY_LABELS[record.category]}. Выберите категорию.",
                                  reply_markup=controls())
    await callback.message.answer("Категории расходов:", reply_markup=category_keyboard())
    await callback.answer()
