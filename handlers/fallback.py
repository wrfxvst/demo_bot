"""
Fallback handlers — registered LAST so they only catch truly unhandled updates.
"""

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

import texts as T
from keyboards.client_kb import main_menu_kb

router = Router()


@router.callback_query()
async def cb_outdated(callback: CallbackQuery) -> None:
    """Catch stale inline buttons that no other handler matched."""
    await callback.answer(T.OUTDATED_BUTTON, show_alert=True)


@router.message(F.text)
async def unknown_text(message: Message) -> None:
    await message.answer(T.UNKNOWN_MESSAGE, reply_markup=main_menu_kb(), parse_mode="HTML")
