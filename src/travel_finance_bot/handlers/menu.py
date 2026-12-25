"""Главное меню, помощь и прерывание диалогов."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from travel_finance_bot.keyboards.menu import controls, main_menu

router = Router()


@router.message(Command("start", "menu"))
@router.message(F.text == "Главное меню")
async def show_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("<b>Travel Finance Bot</b>\nВыберите раздел.", reply_markup=main_menu(), parse_mode="HTML")


@router.message(Command("help"))
@router.message(F.text == "Помощь")
async def show_help(message: Message) -> None:
    await message.answer("Выберите раздел в меню. Для выхода из ввода нажмите Отмена или /cancel.",
                         reply_markup=main_menu())


@router.message(Command("cancel"))
@router.message(F.text == "Отмена")
@router.message(F.text == "Назад")
async def cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Ввод отменён. Главное меню.", reply_markup=main_menu())
