"""
'Мои записи' — view, cancel, reschedule client bookings.
"""

import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

import texts as T
from config import config
from db import crud
from keyboards import client_kb, admin_kb
from keyboards.callbacks import MyBookCB, DateCB, TimeCB, BookCB
from services.slots import get_master_slots, merge_slots, day_utc_bounds, local_time_to_utc, utc_naive_to_local

logger = logging.getLogger(__name__)
router = Router()
TZ = ZoneInfo(config.salon_tz)


class RescheduleFSM(StatesGroup):
    choosing_date = State()
    choosing_time = State()
    confirming    = State()


# ─── My bookings list ─────────────────────────────────────────────────────────

@router.message(F.text == T.BTN_MY)
async def show_my_bookings(
    message: Message, state: FSMContext, session: AsyncSession
) -> None:
    await state.clear()
    client = await crud.get_client_by_tg(session, message.from_user.id)
    if not client:
        await message.answer(
            T.NO_BOOKINGS, reply_markup=client_kb.go_book_kb(), parse_mode="HTML"
        )
        return

    bookings = await crud.get_client_future_bookings(session, client.id)
    if not bookings:
        await message.answer(
            T.NO_BOOKINGS, reply_markup=client_kb.go_book_kb(), parse_mode="HTML"
        )
        return

    for b in bookings:
        starts_local = utc_naive_to_local(b.starts_at, TZ)
        status_label = T.STATUS_CONFIRMED if b.status == "confirmed" else T.STATUS_PENDING
        text = T.MY_BOOKING_CARD.format(
            date_str=T.format_date_long(starts_local.date()),
            time_str=T.format_time(starts_local.time()),
            service_name=b.service.name,
            master_name=b.master.name,
            status=status_label,
        )
        await message.answer(
            text,
            reply_markup=client_kb.my_booking_card_kb(b.id),
            parse_mode="HTML",
        )


# ─── Cancel booking ───────────────────────────────────────────────────────────

@router.callback_query(MyBookCB.filter(F.action == "cancel"))
async def cb_cancel_ask(
    callback: CallbackQuery, callback_data: MyBookCB, session: AsyncSession
) -> None:
    await callback.answer()
    booking = await crud.get_booking(session, callback_data.bid)
    if not booking:
        await callback.answer(T.OUTDATED_BUTTON, show_alert=True)
        return

    starts_local = utc_naive_to_local(booking.starts_at, TZ)
    text = T.CANCEL_CONFIRM_Q.format(
        service_name=booking.service.name,
        date_str=T.format_date_long(starts_local.date()),
        time_str=T.format_time(starts_local.time()),
    )
    await callback.message.edit_text(
        text,
        reply_markup=client_kb.cancel_confirm_kb(callback_data.bid),
        parse_mode="HTML",
    )


@router.callback_query(MyBookCB.filter(F.action == "cancel_ok"))
async def cb_cancel_confirm(
    callback: CallbackQuery, callback_data: MyBookCB, session: AsyncSession, bot: Bot
) -> None:
    await callback.answer()
    booking = await crud.cancel_booking(session, callback_data.bid, by_admin=False)
    if not booking:
        await callback.message.edit_text(T.OUTDATED_BUTTON)
        return

    await callback.message.edit_text(T.CANCELLED_BY_CLIENT, reply_markup=None)

    # Notify admins
    if config.admin_chat_id:
        starts_local = utc_naive_to_local(booking.starts_at, TZ)
        try:
            await bot.send_message(
                config.admin_chat_id,
                T.ADMIN_CANCELLED_BY_CLIENT.format(
                    client_name=booking.client.name or "—",
                    service_name=booking.service.name,
                    date_str=T.format_date_long(starts_local.date()),
                    time_str=T.format_time(starts_local.time()),
                ),
                parse_mode="HTML",
            )
        except Exception as e:
            logger.error("Admin notification failed: %s", e)


@router.callback_query(MyBookCB.filter(F.action == "keep"))
async def cb_keep_booking(
    callback: CallbackQuery, callback_data: MyBookCB, session: AsyncSession
) -> None:
    await callback.answer()
    booking = await crud.get_booking(session, callback_data.bid)
    if not booking:
        await callback.message.edit_text(T.OUTDATED_BUTTON)
        return
    starts_local = utc_naive_to_local(booking.starts_at, TZ)
    status_label = T.STATUS_CONFIRMED if booking.status == "confirmed" else T.STATUS_PENDING
    text = T.MY_BOOKING_CARD.format(
        date_str=T.format_date_long(starts_local.date()),
        time_str=T.format_time(starts_local.time()),
        service_name=booking.service.name,
        master_name=booking.master.name,
        status=status_label,
    )
    await callback.message.edit_text(
        text,
        reply_markup=client_kb.my_booking_card_kb(booking.id),
        parse_mode="HTML",
    )


# ─── Reschedule booking ───────────────────────────────────────────────────────

@router.callback_query(MyBookCB.filter(F.action == "reschedule"))
async def cb_reschedule_start(
    callback: CallbackQuery,
    callback_data: MyBookCB,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
) -> None:
    await callback.answer()
    booking = await crud.get_booking(session, callback_data.bid)
    if not booking:
        await callback.answer(T.OUTDATED_BUTTON, show_alert=True)
        return

    old_starts_local = utc_naive_to_local(booking.starts_at, TZ)

    await state.clear()
    await state.update_data(
        old_booking_id=booking.id,
        service_id=booking.service_id,
        master_id=booking.master_id,
        master_name=booking.master.name,
        service_name=booking.service.name,
        old_date_str=T.format_date_long(old_starts_local.date()),
        old_time_str=T.format_time(old_starts_local.time()),
        is_reschedule=True,
    )

    # Show header and date selection
    header = T.RESCHEDULE_HEADER.format(
        service_name=booking.service.name,
        master_name=booking.master.name,
    )
    await callback.message.edit_text(header, reply_markup=None, parse_mode="HTML")
    await _show_reschedule_dates(bot, callback.message, state, session)


async def _show_reschedule_dates(
    bot: Bot, message: Message, state: FSMContext, session: AsyncSession
) -> None:
    data = await state.get_data()
    service_id = data["service_id"]
    master_id  = data["master_id"]
    settings   = await crud.get_settings(session)
    horizon    = settings.booking_horizon_days if settings else 14
    now_utc    = datetime.utcnow()
    today      = datetime.now(TZ).date()

    all_dates = [today + timedelta(days=i) for i in range(horizon)]
    available = []
    for d in all_dates:
        from handlers.booking import _get_slots
        slots = await _get_slots(session, service_id, master_id, d, now_utc)
        if slots:
            available.append(d)

    sent = await message.answer(
        T.CHOOSE_DATE,
        reply_markup=client_kb.dates_kb(available, all_dates, today),
        parse_mode="HTML",
    )
    await state.update_data(booking_msg_id=sent.message_id)
    await state.set_state(RescheduleFSM.choosing_date)


@router.callback_query(DateCB.filter(), RescheduleFSM.choosing_date)
async def cb_reschedule_date(
    callback: CallbackQuery,
    callback_data: DateCB,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
) -> None:
    await callback.answer()
    if callback_data.d in ("none", "back"):
        return

    await state.update_data(date_str=callback_data.d)
    data = await state.get_data()
    service_id  = data["service_id"]
    master_id   = data["master_id"]
    msg_id      = data["booking_msg_id"]
    target_date = date.fromisoformat(callback_data.d)
    now_utc     = datetime.utcnow()

    from handlers.booking import _get_slots, _edit_msg
    slots = await _get_slots(session, service_id, master_id, target_date, now_utc)
    if not slots:
        await _edit_msg(bot, callback.message.chat.id, msg_id, T.NO_SLOTS, None)
        return

    await _edit_msg(
        bot, callback.message.chat.id, msg_id,
        T.CHOOSE_TIME, client_kb.times_kb(slots),
    )
    await state.set_state(RescheduleFSM.choosing_time)


@router.callback_query(TimeCB.filter(), RescheduleFSM.choosing_time)
async def cb_reschedule_time(
    callback: CallbackQuery,
    callback_data: TimeCB,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
) -> None:
    await callback.answer()
    if callback_data.t == "back":
        await _show_reschedule_dates(bot, callback.message, state, session)
        return

    await state.update_data(time_str=callback_data.t)
    data = await state.get_data()
    msg_id = data["booking_msg_id"]

    # Show reschedule confirmation
    service_name = data["service_name"]
    master_name  = data["master_name"]
    old_date_str = data["old_date_str"]
    old_time_str = data["old_time_str"]
    new_date     = date.fromisoformat(data["date_str"])
    new_time_str = callback_data.t

    text = (
        f"🔁 <b>Перенос записи</b>\n\n"
        f"💇 {service_name} · {master_name}\n\n"
        f"Было: {old_date_str}, {old_time_str}\n"
        f"Станет: {T.format_date_long(new_date)}, {new_time_str}\n\n"
        f"Подтвердить перенос?"
    )
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from keyboards.callbacks import BookCB
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Подтвердить", callback_data=BookCB(action="confirm"))
    builder.button(text="← Назад",       callback_data=TimeCB(t="back"))
    builder.button(text="✖️ Отмена",      callback_data=BookCB(action="cancel"))
    builder.adjust(1)

    from handlers.booking import _edit_msg
    await _edit_msg(
        bot, callback.message.chat.id, msg_id,
        text, builder.as_markup(),
    )
    await state.set_state(RescheduleFSM.confirming)


@router.callback_query(BookCB.filter(F.action == "confirm"), RescheduleFSM.confirming)
async def cb_reschedule_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
) -> None:
    await callback.answer()
    data = await state.get_data()

    service_id     = data["service_id"]
    master_id      = data["master_id"]
    date_str       = data["date_str"]
    time_str       = data["time_str"]
    old_booking_id = data["old_booking_id"]
    old_date_str   = data["old_date_str"]
    old_time_str   = data["old_time_str"]
    msg_id         = data["booking_msg_id"]

    target_date = date.fromisoformat(date_str)
    h, m = map(int, time_str.split(":"))
    from datetime import time as dtime
    slot_time = dtime(h, m)

    service = await crud.get_service(session, service_id)
    starts_utc = local_time_to_utc(target_date, slot_time, TZ)
    ends_utc   = starts_utc + timedelta(minutes=service.duration_minutes)

    client = await crud.get_client_by_tg(session, callback.from_user.id)
    if not client:
        await callback.answer(T.ERROR_GENERIC, show_alert=True)
        return

    # Cancel old booking
    old_booking = await crud.get_booking(session, old_booking_id)
    await crud.cancel_booking(session, old_booking_id, by_admin=False)

    # Create new
    booking = await crud.create_booking_safe(
        session,
        client_id=client.id,
        service_id=service_id,
        master_id=master_id,
        starts_at=starts_utc,
        ends_at=ends_utc,
        rescheduled_from=old_booking_id,
    )

    if not booking:
        from handlers.booking import _edit_msg
        await _edit_msg(
            bot, callback.message.chat.id, msg_id,
            T.SLOT_TAKEN, client_kb.times_kb([]),
        )
        await state.set_state(RescheduleFSM.choosing_time)
        return

    # Notify admin
    if config.admin_chat_id and old_booking:
        new_starts_local = utc_naive_to_local(booking.starts_at, TZ)
        try:
            await bot.send_message(
                config.admin_chat_id,
                T.ADMIN_RESCHEDULED.format(
                    client_name=client.name or "—",
                    service_name=service.name,
                    old_date=old_date_str,
                    old_time=old_time_str,
                    new_date=T.format_date_long(new_starts_local.date()),
                    new_time=T.format_time(new_starts_local.time()),
                ),
                reply_markup=admin_kb.new_booking_kb(booking.id),
                parse_mode="HTML",
            )
        except Exception as e:
            logger.error("Admin reschedule notification failed: %s", e)

    new_starts_local = utc_naive_to_local(booking.starts_at, TZ)
    from handlers.booking import _edit_msg
    await _edit_msg(
        bot, callback.message.chat.id, msg_id,
        T.RESCHEDULE_SUCCESS.format(
            old_date=old_date_str,
            old_time=old_time_str,
            new_date=T.format_date_long(new_starts_local.date()),
            new_time=T.format_time(new_starts_local.time()),
        ),
        None,
    )

    await state.clear()
    from keyboards.client_kb import main_menu_kb
    await callback.message.answer(T.MAIN_MENU, reply_markup=main_menu_kb())
