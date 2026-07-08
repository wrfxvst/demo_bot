"""
Multi-step booking flow (FSM).

FSM data keys:
  service_id      int
  master_id       int | None  (None = "any")
  master_count    int         (number of masters for selected service)
  date_str        str         "YYYY-MM-DD"
  time_str        str         "HH:MM"
  client_name     str
  client_phone    str
  phone_from_db   bool        (True = phone was pre-filled from DB)
  booking_msg_id  int         (message to edit for inline steps)
  phone_kb_msg_id int | None  (phone-sharing reply keyboard message)
  is_reschedule   bool
  old_booking_id  int | None
"""

import logging
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Router, F, Bot
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

import texts as T
from config import config
from db import crud
from db.models import Booking
from keyboards import client_kb, admin_kb
from keyboards.callbacks import ServiceCB, MasterCB, DateCB, TimeCB, BookCB
from services.slots import (
    get_master_slots, merge_slots, day_utc_bounds, local_time_to_utc, utc_naive_to_local,
)

logger = logging.getLogger(__name__)
router = Router()

TZ = ZoneInfo(config.salon_tz)


# ─── States ───────────────────────────────────────────────────────────────────

class BookingFSM(StatesGroup):
    choosing_service = State()
    choosing_master  = State()
    choosing_date    = State()
    choosing_time    = State()
    entering_name    = State()
    entering_phone   = State()
    confirming       = State()


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _normalize_phone(raw: str) -> str | None:
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits[0] in ("7", "8"):
        return "+7" + digits[1:]
    if len(digits) == 10:
        return "+7" + digits
    return None


async def _build_slot_data(
    session: AsyncSession,
    service_id: int,
    master_id: int | None,
    target_date: date,
    now_utc: datetime,
) -> tuple[list, list[tuple[datetime, datetime]]]:
    """Return (masters, bookings_as_tuple_list) needed by slot functions."""
    settings = await crud.get_settings(session)
    if master_id:
        masters = [await crud.get_master(session, master_id)]
    else:
        masters = await crud.get_masters_for_service(session, service_id)

    day_start, day_end = day_utc_bounds(target_date, TZ)
    master_ids = [m.id for m in masters if m]

    bookings = await crud.get_active_bookings_for_masters_utc(
        session, master_ids, day_start, day_end
    )
    booking_tuples = [(b.starts_at, b.ends_at) for b in bookings]
    return masters, booking_tuples, settings


async def _get_slots(
    session: AsyncSession,
    service_id: int,
    master_id: int | None,
    target_date: date,
    now_utc: datetime,
) -> list:
    """Return sorted available time slots (datetime.time objects in local TZ)."""
    service = await crud.get_service(session, service_id)
    if not service:
        return []

    masters, booking_tuples, settings = await _build_slot_data(
        session, service_id, master_id, target_date, now_utc
    )

    day_start, day_end = day_utc_bounds(target_date, TZ)
    slot_lists = []
    for master in masters:
        if not master:
            continue
        schedule = await crud.get_master_schedule_for_day(
            session, master.id, target_date.weekday()
        )
        if not schedule:
            continue

        master_specific_bookings = await crud.get_active_bookings_for_master_utc(
            session, master.id, day_start, day_end
        )
        master_tuples = [(b.starts_at, b.ends_at) for b in master_specific_bookings]

        slots = get_master_slots(
            master_start=schedule.start if not schedule.is_day_off else None,
            master_end=schedule.end if not schedule.is_day_off else None,
            is_day_off=schedule.is_day_off,
            salon_work_start=settings.work_start,
            salon_work_end=settings.work_end,
            service_duration=service.duration_minutes,
            slot_step=settings.slot_step_minutes,
            target_date=target_date,
            tz=TZ,
            existing_bookings=master_tuples,
            min_lead_minutes=settings.min_lead_minutes,
            now_utc=now_utc,
        )
        slot_lists.append(slots)

    return merge_slots(slot_lists)


async def _get_available_dates(
    session: AsyncSession,
    service_id: int,
    master_id: int | None,
    horizon_days: int,
) -> tuple[list[date], list[date]]:
    """Return (available_dates, all_dates_in_horizon)."""
    now_utc = datetime.utcnow()
    today_local = datetime.now(TZ).date()
    all_dates = [today_local + timedelta(days=i) for i in range(horizon_days)]
    available = []
    for d in all_dates:
        slots = await _get_slots(session, service_id, master_id, d, now_utc)
        if slots:
            available.append(d)
    return available, all_dates


async def _edit_msg(bot: Bot, chat_id: int, msg_id: int, text: str, kb=None) -> None:
    try:
        await bot.edit_message_text(
            text, chat_id=chat_id, message_id=msg_id,
            reply_markup=kb, parse_mode="HTML",
        )
    except Exception:
        pass


async def _send_admin_notification(
    bot: Bot, session: AsyncSession, booking: Booking
) -> None:
    if not config.admin_chat_id:
        return

    tz = TZ
    settings = await crud.get_settings(session)
    starts_local = utc_naive_to_local(booking.starts_at, tz)
    ends_local   = utc_naive_to_local(booking.ends_at,   tz)

    username = f"@{booking.client.tg_username}" if booking.client.tg_username else "нет"
    text = T.ADMIN_NEW_BOOKING.format(
        short_code=booking.short_code,
        client_name=booking.client.name or "—",
        phone=booking.client.phone or "—",
        username=username,
        service_name=booking.service.name,
        price=T.format_price(booking.service.price),
        duration=T.format_duration(booking.service.duration_minutes),
        master_name=booking.master.name,
        date_str=T.format_date_long(starts_local.date()),
        time_str=T.format_time(starts_local.time()),
        end_time_str=T.format_time(ends_local.time()),
    )
    try:
        await bot.send_message(
            config.admin_chat_id,
            text,
            reply_markup=admin_kb.new_booking_kb(booking.id),
            parse_mode="HTML",
        )
    except Exception as e:
        logger.error("Failed to notify admin chat: %s", e)


# ─── Entry: start booking ─────────────────────────────────────────────────────

@router.message(F.text == T.BTN_BOOK)
async def start_booking(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    await _show_services(message, state, session)


# Catch "start booking" from inline keyboard (go_book_kb used in info/my_bookings)
@router.callback_query(BookCB.filter(F.action == "start"))
async def cb_start_booking(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    await callback.answer()
    await state.clear()
    await _show_services(callback.message, state, session)


async def _show_services(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
) -> None:
    services = await crud.get_active_services(session)
    kb = client_kb.services_kb(services)
    sent = await message.answer(T.CHOOSE_SERVICE, reply_markup=kb)
    await state.update_data(booking_msg_id=sent.message_id)
    await state.set_state(BookingFSM.choosing_service)


# ─── Step 1: service selected ─────────────────────────────────────────────────

@router.callback_query(ServiceCB.filter(), BookingFSM.choosing_service)
async def cb_service_selected(
    callback: CallbackQuery,
    callback_data: ServiceCB,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
) -> None:
    await callback.answer()
    service_id = callback_data.id
    await state.update_data(service_id=service_id)

    masters = await crud.get_masters_for_service(session, service_id)
    data = await state.get_data()
    msg_id = data["booking_msg_id"]

    if not masters:
        services = await crud.get_active_services(session)
        await _edit_msg(
            bot, callback.message.chat.id, msg_id,
            T.NO_MASTERS, client_kb.services_kb(services),
        )
        await state.set_state(BookingFSM.choosing_service)
        return

    await state.update_data(master_count=len(masters))

    if len(masters) == 1:
        # Auto-select
        await state.update_data(master_id=masters[0].id)
        await _show_dates(bot, callback.message, state, session, msg_id)
    else:
        await _edit_msg(
            bot, callback.message.chat.id, msg_id,
            T.CHOOSE_MASTER, client_kb.masters_kb(masters),
        )
        await state.set_state(BookingFSM.choosing_master)


# ─── Step 2: master selected ──────────────────────────────────────────────────

@router.callback_query(MasterCB.filter(), BookingFSM.choosing_master)
async def cb_master_selected(
    callback: CallbackQuery,
    callback_data: MasterCB,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
) -> None:
    await callback.answer()
    data = await state.get_data()
    msg_id = data["booking_msg_id"]

    if callback_data.id == -1:
        # Back to service selection
        services = await crud.get_active_services(session)
        await _edit_msg(
            bot, callback.message.chat.id, msg_id,
            T.CHOOSE_SERVICE, client_kb.services_kb(services),
        )
        await state.set_state(BookingFSM.choosing_service)
        return

    master_id = callback_data.id if callback_data.id != 0 else None
    await state.update_data(master_id=master_id)
    await _show_dates(bot, callback.message, state, session, msg_id)


# ─── Step 3: show dates ───────────────────────────────────────────────────────

async def _show_dates(
    bot: Bot,
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    msg_id: int,
) -> None:
    data = await state.get_data()
    service_id = data["service_id"]
    master_id  = data.get("master_id")  # None = any

    settings = await crud.get_settings(session)
    horizon = settings.booking_horizon_days if settings else 14

    available, all_dates = await _get_available_dates(session, service_id, master_id, horizon)
    today = datetime.now(TZ).date()

    if not available:
        await _edit_msg(
            bot, message.chat.id, msg_id,
            T.NO_DATES.format(days=horizon),
            client_kb.cancel_only_kb(),
        )
        return

    await _edit_msg(
        bot, message.chat.id, msg_id,
        T.CHOOSE_DATE, client_kb.dates_kb(available, all_dates, today),
    )
    await state.set_state(BookingFSM.choosing_date)


# ─── Step 3: date selected ────────────────────────────────────────────────────

@router.callback_query(DateCB.filter(), BookingFSM.choosing_date)
async def cb_date_selected(
    callback: CallbackQuery,
    callback_data: DateCB,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
) -> None:
    await callback.answer()
    data = await state.get_data()
    msg_id = data["booking_msg_id"]

    if callback_data.d == "none":
        return  # unavailable date, ignore

    if callback_data.d == "back":
        # Back to master selection (or service if master was auto-skipped)
        master_count = data.get("master_count", 0)
        service_id = data["service_id"]
        if master_count <= 1:
            services = await crud.get_active_services(session)
            await _edit_msg(
                bot, callback.message.chat.id, msg_id,
                T.CHOOSE_SERVICE, client_kb.services_kb(services),
            )
            await state.set_state(BookingFSM.choosing_service)
        else:
            masters = await crud.get_masters_for_service(session, service_id)
            await _edit_msg(
                bot, callback.message.chat.id, msg_id,
                T.CHOOSE_MASTER, client_kb.masters_kb(masters),
            )
            await state.set_state(BookingFSM.choosing_master)
        return

    await state.update_data(date_str=callback_data.d)
    await _show_times(bot, callback.message, state, session, msg_id)


# ─── Step 4: show time slots ──────────────────────────────────────────────────

async def _show_times(
    bot: Bot,
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    msg_id: int,
) -> None:
    data = await state.get_data()
    service_id = data["service_id"]
    master_id  = data.get("master_id")
    target_date = date.fromisoformat(data["date_str"])
    now_utc = datetime.utcnow()

    slots = await _get_slots(session, service_id, master_id, target_date, now_utc)

    if not slots:
        # No slots, re-show dates
        settings = await crud.get_settings(session)
        horizon = settings.booking_horizon_days if settings else 14
        available, all_dates = await _get_available_dates(session, service_id, master_id, horizon)
        today = datetime.now(TZ).date()
        await _edit_msg(
            bot, message.chat.id, msg_id,
            T.NO_SLOTS, client_kb.dates_kb(available, all_dates, today),
        )
        await state.set_state(BookingFSM.choosing_date)
        return

    await _edit_msg(
        bot, message.chat.id, msg_id,
        T.CHOOSE_TIME, client_kb.times_kb(slots),
    )
    await state.set_state(BookingFSM.choosing_time)


# ─── Step 4: time selected ────────────────────────────────────────────────────

@router.callback_query(TimeCB.filter(), BookingFSM.choosing_time)
async def cb_time_selected(
    callback: CallbackQuery,
    callback_data: TimeCB,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
) -> None:
    await callback.answer()
    data = await state.get_data()
    msg_id = data["booking_msg_id"]

    if callback_data.t == "back":
        settings = await crud.get_settings(session)
        horizon = settings.booking_horizon_days if settings else 14
        service_id = data["service_id"]
        master_id  = data.get("master_id")
        available, all_dates = await _get_available_dates(session, service_id, master_id, horizon)
        today = datetime.now(TZ).date()
        await _edit_msg(
            bot, callback.message.chat.id, msg_id,
            T.CHOOSE_DATE, client_kb.dates_kb(available, all_dates, today),
        )
        await state.set_state(BookingFSM.choosing_date)
        return

    await state.update_data(time_str=callback_data.t)

    # Check if client already has phone
    client = await crud.get_client_by_tg(session, callback.from_user.id)
    if client and client.phone:
        await state.update_data(
            client_name=client.name or "",
            client_phone=client.phone,
            phone_from_db=True,
        )
        await _show_confirm(bot, callback.message, state, session, msg_id)
    else:
        # Ask for name first
        await _edit_msg(
            bot, callback.message.chat.id, msg_id,
            T.ENTER_NAME, client_kb.cancel_only_kb(),
        )
        await state.set_state(BookingFSM.entering_name)


# ─── Step 5a: entering name ───────────────────────────────────────────────────

@router.message(BookingFSM.entering_name, F.text)
async def receive_name(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot
) -> None:
    name = message.text.strip()
    if len(name) > 200:
        name = name[:200]
        await message.answer(T.NAME_TOO_LONG)

    await state.update_data(client_name=name)
    data = await state.get_data()
    msg_id = data["booking_msg_id"]

    # Ask for phone: edit the booking message + send reply keyboard
    await _edit_msg(
        bot, message.chat.id, msg_id,
        T.ENTER_PHONE, client_kb.cancel_only_kb(),
    )
    phone_msg = await message.answer(
        "📱", reply_markup=client_kb.phone_share_kb()
    )
    await state.update_data(phone_kb_msg_id=phone_msg.message_id)
    await state.set_state(BookingFSM.entering_phone)


# ─── Step 5b: entering phone (text or contact) ────────────────────────────────

@router.message(BookingFSM.entering_phone, F.contact)
async def receive_phone_contact(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot
) -> None:
    raw = message.contact.phone_number or ""
    await _process_phone(message, state, session, bot, raw)


@router.message(BookingFSM.entering_phone, F.text)
async def receive_phone_text(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot
) -> None:
    raw = message.text or ""
    await _process_phone(message, state, session, bot, raw)


async def _process_phone(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot, raw: str
) -> None:
    phone = _normalize_phone(raw)
    if not phone:
        await message.answer(T.PHONE_INVALID, reply_markup=client_kb.phone_share_kb())
        return

    data = await state.get_data()
    msg_id = data["booking_msg_id"]
    phone_kb_msg_id = data.get("phone_kb_msg_id")

    await state.update_data(client_phone=phone, phone_from_db=False)

    # Remove phone reply keyboard
    try:
        if phone_kb_msg_id:
            await bot.delete_message(message.chat.id, phone_kb_msg_id)
    except Exception:
        pass
    # Clean up user's contact/text message
    try:
        await message.delete()
    except Exception:
        pass

    # Send a blank message to remove the reply keyboard from UI
    rm = await bot.send_message(message.chat.id, "⏳", reply_markup=client_kb.remove_kb())
    try:
        await bot.delete_message(message.chat.id, rm.message_id)
    except Exception:
        pass

    await _show_confirm(bot, message, state, session, msg_id)


# ─── Confirm: change phone ────────────────────────────────────────────────────

@router.callback_query(BookCB.filter(F.action == "change_phone"), BookingFSM.confirming)
async def cb_change_phone(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, bot: Bot
) -> None:
    await callback.answer()
    data = await state.get_data()
    msg_id = data["booking_msg_id"]

    await _edit_msg(
        bot, callback.message.chat.id, msg_id,
        T.ENTER_PHONE, client_kb.cancel_only_kb(),
    )
    phone_msg = await callback.message.answer(
        "📱", reply_markup=client_kb.phone_share_kb()
    )
    await state.update_data(phone_kb_msg_id=phone_msg.message_id)
    await state.set_state(BookingFSM.entering_phone)


# ─── Step 6: show confirmation ────────────────────────────────────────────────

async def _show_confirm(
    bot: Bot,
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    msg_id: int,
) -> None:
    data = await state.get_data()
    service_id  = data["service_id"]
    master_id   = data.get("master_id")
    date_str    = data["date_str"]
    time_str    = data["time_str"]
    client_name = data.get("client_name", "")
    client_phone = data.get("client_phone", "")
    phone_from_db = data.get("phone_from_db", False)

    service = await crud.get_service(session, service_id)
    if master_id:
        master = await crud.get_master(session, master_id)
        master_name = master.name if master else "—"
    else:
        master_name = "Любой мастер"

    target_date = date.fromisoformat(date_str)

    text = T.CONFIRM_CARD.format(
        service_name=service.name,
        price=T.format_price(service.price),
        duration=T.format_duration(service.duration_minutes),
        master_name=master_name,
        date_str=T.format_date_long(target_date),
        time_str=time_str,
        client_name=client_name or "—",
        phone=client_phone,
    )
    if phone_from_db:
        text += T.CONFIRM_EXISTING_PHONE

    await _edit_msg(
        bot, message.chat.id, msg_id,
        text, client_kb.confirm_kb(has_saved_phone=phone_from_db),
    )
    await state.set_state(BookingFSM.confirming)


# ─── Confirm: back ────────────────────────────────────────────────────────────

@router.callback_query(BookCB.filter(F.action == "back"), BookingFSM.confirming)
async def cb_confirm_back(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, bot: Bot
) -> None:
    await callback.answer()
    data = await state.get_data()
    msg_id = data["booking_msg_id"]
    await _show_times(bot, callback.message, state, session, msg_id)


# ─── Confirm: cancel ─────────────────────────────────────────────────────────

@router.callback_query(BookCB.filter(F.action == "cancel"))
async def cb_cancel_booking(
    callback: CallbackQuery, state: FSMContext
) -> None:
    await callback.answer()
    await state.clear()
    from keyboards.client_kb import main_menu_kb
    await callback.message.edit_text(T.CANCELLED, reply_markup=None)
    await callback.message.answer(T.MAIN_MENU, reply_markup=main_menu_kb())


# ─── Step 7: confirm ──────────────────────────────────────────────────────────

@router.callback_query(BookCB.filter(F.action == "confirm"), BookingFSM.confirming)
async def cb_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
) -> None:
    await callback.answer()
    data = await state.get_data()

    service_id   = data["service_id"]
    master_id    = data.get("master_id")  # None = any
    date_str     = data["date_str"]
    time_str     = data["time_str"]
    client_name  = data.get("client_name", "")
    client_phone = data.get("client_phone", "")
    msg_id = data["booking_msg_id"]

    target_date = date.fromisoformat(date_str)
    h, m = map(int, time_str.split(":"))
    from datetime import time as dtime
    slot_time = dtime(h, m)

    service = await crud.get_service(session, service_id)

    starts_utc = local_time_to_utc(target_date, slot_time, TZ)
    ends_utc   = starts_utc + timedelta(minutes=service.duration_minutes)

    # Resolve "any master"
    if master_id is None:
        masters = await crud.get_masters_for_service(session, service_id)
        master_ids = [m.id for m in masters]
        day_start, day_end = day_utc_bounds(target_date, TZ)
        resolved_master_id = await crud.get_least_busy_master(
            session, master_ids, day_start, day_end, starts_utc, ends_utc
        )
        if not resolved_master_id:
            # Slot taken, re-show
            await _show_times_after_conflict(bot, callback.message, state, session, msg_id)
            return
    else:
        resolved_master_id = master_id

    # Get or create client
    client, _ = await crud.get_or_create_client(
        session, callback.from_user.id, callback.from_user.username
    )
    await crud.update_client(session, client.id, name=client_name, phone=client_phone)
    await session.commit()
    await session.refresh(client)

    # Create booking (race-safe)
    booking = await crud.create_booking_safe(
        session,
        client_id=client.id,
        service_id=service_id,
        master_id=resolved_master_id,
        starts_at=starts_utc,
        ends_at=ends_utc,
    )

    if not booking:
        # Slot taken
        await _show_times_after_conflict(bot, callback.message, state, session, msg_id)
        return

    # Success
    master = await crud.get_master(session, resolved_master_id)
    starts_local = utc_naive_to_local(booking.starts_at, TZ)

    # Reload booking with relationships
    booking = await crud.get_booking(session, booking.id)

    # Notify admin
    await _send_admin_notification(bot, session, booking)

    text = T.BOOKING_SUCCESS.format(
        service_name=service.name,
        master_name=master.name if master else "—",
        date_str=T.format_date_long(starts_local.date()),
        time_str=T.format_time(starts_local.time()),
    )

    await state.clear()
    from keyboards.client_kb import main_menu_kb
    await callback.message.edit_text(text, reply_markup=None, parse_mode="HTML")
    await callback.message.answer(T.MAIN_MENU, reply_markup=main_menu_kb())


async def _show_times_after_conflict(
    bot: Bot,
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    msg_id: int,
) -> None:
    data = await state.get_data()
    service_id  = data["service_id"]
    master_id   = data.get("master_id")
    date_str    = data["date_str"]
    target_date = date.fromisoformat(date_str)
    now_utc     = datetime.utcnow()

    slots = await _get_slots(session, service_id, master_id, target_date, now_utc)

    if not slots:
        # All slots taken on this day – go back to date selection
        settings = await crud.get_settings(session)
        horizon = settings.booking_horizon_days if settings else 14
        available, all_dates = await _get_available_dates(session, service_id, master_id, horizon)
        today = datetime.now(TZ).date()
        await _edit_msg(
            bot, message.chat.id, msg_id,
            T.SLOT_TAKEN + "\n\n" + T.CHOOSE_DATE,
            client_kb.dates_kb(available, all_dates, today),
        )
        await state.set_state(BookingFSM.choosing_date)
    else:
        await _edit_msg(
            bot, message.chat.id, msg_id,
            T.SLOT_TAKEN, client_kb.times_kb(slots),
        )
        await state.set_state(BookingFSM.choosing_time)
