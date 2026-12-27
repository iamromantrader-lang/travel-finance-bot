"""Подтверждённое удаление расхода."""

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from travel_finance_bot.keyboards.menu import confirmation


router = Router()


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
    await callback.message.answer("🗑️ Удалить расход?", reply_markup=confirmation(f"op:deleteok:{operation_id}"))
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
            await callback.message.answer("✅ Расход удалён.")
    except (ValueError, LookupError):
        await callback.answer("Расход уже удалён или недоступен", show_alert=True)
        return
    await callback.answer()
