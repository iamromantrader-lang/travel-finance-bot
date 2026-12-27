"""Главное меню, помощь и прерывание диалогов."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from travel_finance_bot.handlers.operations import category_keyboard
from travel_finance_bot.keyboards.menu import controls, main_menu
from travel_finance_bot.presenters.dates import DATE_HINT
from travel_finance_bot.states.dialogs import ConvertFlow, HistoryFlow, OperationFlow, TripFlow

router = Router()

WELCOME = (
    "<b>👋 Добро пожаловать в Travel Finance Bot!</b>\n\n"
    "Я твой персональный финансовый помощник для путешествий.\n\n"
    "<b>Что я умею:</b>\n\n"
    "💱 Показывать актуальные курсы валют.\n"
    "🔄 Конвертировать валюты.\n"
    "✈️ Планировать поездки и вести учёт расходов по каждой из них.\n"
    "💰 Планировать бюджет поездки.\n"
    "🛒 Учитывать расходы и пополнения.\n"
    "📋 Вести историю финансовых операций.\n"
    "📊 Анализировать расходы по категориям.\n"
    "⚙️ Настраивать персональные параметры.\n\n"
    "Планируй путешествия, контролируй расходы и управляй своими финансами в одном месте.\n\n"
    "Выбери нужный раздел в меню ниже 👇"
)


@router.message(Command("start"))
async def show_welcome(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(WELCOME, reply_markup=main_menu(), parse_mode="HTML")


@router.message(Command("menu"))
@router.message(F.text == "Главное меню")
async def show_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("<b>Travel Finance Bot</b>\nВыберите раздел.", reply_markup=main_menu(), parse_mode="HTML")


@router.message(Command("help"))
@router.message(F.text == "ℹ️ Помощь")
async def show_help(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("<b>ℹ️ Помощь</b>\n\nВыберите раздел в меню. Для выхода из ввода нажмите 🚫 Отмена или /cancel.",
                         reply_markup=main_menu(), parse_mode="HTML")


@router.message(Command("cancel"))
@router.message(F.text == "🚫 Отмена")
async def cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("🚫 Ввод отменён. Главное меню.", reply_markup=main_menu())


@router.message(F.text == "🔙 Назад")
async def back(message: Message, state: FSMContext, trips, operations) -> None:
    groups = ((ConvertFlow.source, ConvertFlow.target, ConvertFlow.amount),
              (TripFlow.name, TripFlow.country, TripFlow.start, TripFlow.end,
               TripFlow.travelers, TripFlow.total, TripFlow.currency,
               TripFlow.destination_currency, TripFlow.confirm),
              (OperationFlow.category, OperationFlow.amount, OperationFlow.currency,
               OperationFlow.operation_date, OperationFlow.description,
               OperationFlow.manual_rate, OperationFlow.confirm),
              (HistoryFlow.start, HistoryFlow.end, HistoryFlow.category))
    current = await state.get_state()
    data = await state.get_data()
    if current == HistoryFlow.start.state:
        from travel_finance_bot.handlers.history import show

        await state.set_state(None)
        await show(message, message.from_user.id, state, trips, operations, restore_menu=True)
        return
    if current == OperationFlow.amount.state and data.get("kind") == "topup":
        await cancel(message, state)
        return
    if current == OperationFlow.confirm.state and data.get("trip_id"):
        try:
            plan = await trips.get(message.from_user.id, data["trip_id"])
        except LookupError:
            await cancel(message, state)
            return
        if data.get("currency") == plan.currency:
            await state.set_state(OperationFlow.description)
            await message.answer("Введите описание или нажмите Пропустить описание.",
                                 reply_markup=controls("Пропустить описание"))
            return
    for group in groups:
        for index, step in enumerate(group):
            if step.state == current and index > 0:
                previous = group[index - 1]
                await state.set_state(previous)
                if previous == OperationFlow.category:
                    await message.answer("Выберите категорию расхода.", reply_markup=controls())
                    await message.answer("Категории расходов:", reply_markup=category_keyboard())
                elif previous in (OperationFlow.operation_date, TripFlow.start, TripFlow.end,
                                  HistoryFlow.start, HistoryFlow.end):
                    choices = ("Сегодня",) if previous == OperationFlow.operation_date else (
                        ("Без ограничения",) if previous in (HistoryFlow.start, HistoryFlow.end) else ())
                    await message.answer(f"Введите дату: {DATE_HINT}.", reply_markup=controls(*choices))
                elif previous == OperationFlow.manual_rate:
                    data = await state.get_data()
                    try:
                        plan = await trips.get(message.from_user.id, data["trip_id"])
                    except LookupError:
                        await cancel(message, state)
                        return
                    await message.answer(f"Курс: сколько {plan.currency} соответствует 1 {data['currency']}?",
                                         reply_markup=controls("Использовать доступный курс", "Ввести курс вручную"))
                elif previous == OperationFlow.description:
                    await message.answer("Введите описание или нажмите Пропустить описание.",
                                         reply_markup=controls("Пропустить описание"))
                else:
                    await message.answer("Вернулись к предыдущему шагу. Введите значение.",
                                         reply_markup=controls())
                return
    await cancel(message, state)
