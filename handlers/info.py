from aiogram import Router, F
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

import texts as T
from db.crud import get_active_services, get_settings
from keyboards.callbacks import BookCB

router = Router()


@router.message(F.text == T.BTN_SERVICES)
async def show_services(message: Message, session: AsyncSession) -> None:
    services = await get_active_services(session)
    text = T.PRICE_LIST_HEADER
    for svc in services:
        text += T.PRICE_LINE.format(
            name=svc.name,
            price=T.format_price(svc.price),
            duration=T.format_duration(svc.duration_minutes),
        )

    builder = InlineKeyboardBuilder()
    builder.button(text=T.BTN_BOOK, callback_data=BookCB(action="start"))
    await message.answer(text, reply_markup=builder.as_markup(), parse_mode="HTML")


@router.message(F.text == T.BTN_CONTACTS)
async def show_contacts(message: Message, session: AsyncSession) -> None:
    settings = await get_settings(session)
    if not settings:
        await message.answer("Информация временно недоступна.")
        return

    text = T.CONTACTS_TEXT.format(
        salon_name=settings.salon_name,
        address=settings.address or "—",
        phone=settings.phone or "—",
        work_start=settings.work_start,
        work_end=settings.work_end,
    )

    builder = InlineKeyboardBuilder()
    if settings.maps_url:
        builder.button(text="🗺 Открыть на карте", url=settings.maps_url)
    builder.button(text=T.BTN_BOOK, callback_data=BookCB(action="start"))
    builder.adjust(1)

    await message.answer(text, reply_markup=builder.as_markup(), parse_mode="HTML")
