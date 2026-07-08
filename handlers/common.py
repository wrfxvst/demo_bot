import logging
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

import texts as T
from db.crud import get_settings
from keyboards.client_kb import main_menu_kb
from config import config

logger = logging.getLogger(__name__)
router = Router()


async def send_main_menu(message: Message, session: AsyncSession) -> None:
    settings = await get_settings(session)
    salon_name = settings.salon_name if settings else "Салон"
    prefix = T.DEMO_BANNER if config.demo_mode else ""
    text = prefix + T.WELCOME.format(salon_name=salon_name)
    await message.answer(text, reply_markup=main_menu_kb(), parse_mode="HTML")


@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    await send_main_menu(message, session)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(T.CANCELLED, reply_markup=main_menu_kb())


# "Отмена" from phone share reply keyboard
@router.message(F.text == "✖️ Отмена")
async def btn_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(T.CANCELLED, reply_markup=main_menu_kb())
