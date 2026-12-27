"""Просмотр курсов и диалог конвертации."""

from decimal import Decimal, InvalidOperation

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from travel_finance_bot.api.currency import CurrencyError
from travel_finance_bot.keyboards.menu import controls, main_menu
from travel_finance_bot.presenters.dates import format_timestamp
from travel_finance_bot.presenters.finance import format_rate, money, safe
from travel_finance_bot.services.converter import currency_code
from travel_finance_bot.states.dialogs import ConvertFlow

router = Router()


def actions() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Поменять направление", callback_data="conv:swap")], [
        InlineKeyboardButton(text="Повторить", callback_data="conv:repeat")]])


@router.message(Command("rates"))
@router.message(F.text == "💱 Курсы валют")
async def rates(message: Message, state: FSMContext, rate_provider, converter, trips) -> None:
    await state.clear()
    try:
        snapshot = await rate_provider.get_rates("USD")
        preferred = await trips.preferred_currency(message.from_user.id) or "USD"
        lines = ["<b>💱 Курсы валют</b>", f"Базовая валюта: <b>{preferred}</b>", ""]
        for code in sorted(set(snapshot.rates) | {snapshot.base}):
            if code != preferred:
                rate = converter.cross_rate(preferred, code, snapshot)
                lines.append(f"1 {preferred} = {format_rate(rate)} {code}")
        lines.append("")
        lines.append(f"Обновлено: {format_timestamp(snapshot.as_of or snapshot.retrieved_at)}")
        lines.append(f"Источник: {safe((snapshot.source or 'не указан')[:200])}")
        if snapshot.stale:
            lines.append("⚠️ Показан устаревший курс")
        await message.answer("\n".join(lines), reply_markup=main_menu(), parse_mode="HTML")
    except CurrencyError:
        await message.answer("❌ Валютные данные сейчас недоступны.", reply_markup=main_menu())


@router.message(Command("convert"))
@router.message(F.text == "🔄 Конвертер валют")
async def start_convert(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(ConvertFlow.source)
    await message.answer("<b>🔄 Конвертер валют</b>\n\nВведите исходную валюту, например USD.", reply_markup=controls(), parse_mode="HTML")


@router.message(ConvertFlow.source)
async def source(message: Message, state: FSMContext) -> None:
    try:
        code = currency_code(message.text or "")
    except ValueError:
        await message.answer("Введите трёхбуквенный код валюты.")
        return
    await state.update_data(source=code)
    await state.set_state(ConvertFlow.target)
    await message.answer("Введите целевую валюту.")


@router.message(ConvertFlow.target)
async def target(message: Message, state: FSMContext) -> None:
    try:
        code = currency_code(message.text or "")
    except ValueError:
        await message.answer("Введите трёхбуквенный код валюты.")
        return
    await state.update_data(target=code)
    await state.set_state(ConvertFlow.amount)
    await message.answer("Введите сумму для конвертации.")


@router.message(ConvertFlow.amount)
async def amount(message: Message, state: FSMContext, converter, rate_provider) -> None:
    try:
        if len(message.text or "") > 100:
            raise ValueError("Сумма слишком длинная")
        value = Decimal((message.text or "").replace(",", "."))
        data = await state.get_data()
        result, snapshot = await converter.convert_with_snapshot(value, data["source"], data["target"])
    except (InvalidOperation, ValueError, CurrencyError):
        await message.answer("❌ Сумма или валютные данные некорректны либо недоступны. Проверьте ввод.")
        return
    await state.update_data(amount=str(value))
    await message.answer(
        f"<b>🔄 Конвертер валют</b>\n\n<b>{money(value, data['source'])} = {money(result, data['target'])}</b>\n\n"
        f"Источник: {safe((snapshot.source or 'не указан')[:200])}\n"
        f"Обновлено: {format_timestamp(snapshot.as_of or snapshot.retrieved_at)}"
        + ("\n⚠️ Использован устаревший курс" if snapshot.stale else ""),
        reply_markup=actions(), parse_mode="HTML")


@router.callback_query(F.data.in_({"conv:swap", "conv:repeat"}))
async def repeat(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    if not data.get("source") or not data.get("target"):
        await callback.answer("Диалог устарел", show_alert=True)
        return
    if callback.data == "conv:swap":
        await state.update_data(source=data["target"], target=data["source"])
    await state.set_state(ConvertFlow.amount)
    await callback.message.answer("Введите новую сумму.", reply_markup=controls())
    await callback.answer()
