"""
Admin panel and callbacks from the admin group chat.
"""

import csv
import io
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Router, F, Bot
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, BufferedInputFile
from sqlalchemy.ext.asyncio import AsyncSession

import texts as T
from config import config
from db import crud
from keyboards import admin_kb
from keyboards.callbacks import AdminCB, ReminderCB
from keyboards.client_kb import main_menu_kb, reminder_kb, reminder_cancel_confirm_kb
from services.slots import utc_naive_to_local

logger = logging.getLogger(__name__)
router = Router()
TZ = ZoneInfo(config.salon_tz)


# ─── /admin command ───────────────────────────────────────────────────────────

@router.message(Command("admin"))
async def cmd_admin(message: Message, session: AsyncSession) -> None:
    if not await crud.is_admin(session, message.from_user.id):
        await message.answer(T.NOT_ADMIN)
        return
    await message.answer(T.ADMIN_PANEL_HEADER, reply_markup=admin_kb.admin_panel_kb())


# ─── Admin panel inline callbacks ────────────────────────────────────────────

@router.callback_query(AdminCB.filter(F.action == "today"))
async def cb_admin_today(
    callback: CallbackQuery, session: AsyncSession
) -> None:
    await callback.answer()
    if not await crud.is_admin(session, callback.from_user.id):
        await callback.answer(T.NOT_ADMIN, show_alert=True)
        return

    now_local = datetime.now(TZ)
    today = now_local.date()
    day_start = datetime(today.year, today.month, today.day, tzinfo=TZ).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    day_end   = day_start + timedelta(days=1)

    bookings = await crud.get_today_bookings(session, day_start, day_end)
    if not bookings:
        await callback.message.edit_text(
            T.ADMIN_TODAY_EMPTY,
            reply_markup=admin_kb.admin_panel_kb(),
        )
        return

    # Group by master
    by_master: dict[str, list] = {}
    for b in bookings:
        key = b.master.name
        by_master.setdefault(key, []).append(b)

    lines = [f"📋 <b>Расписание на сегодня, {T.format_date_long(today)}</b>\n"]
    for master_name, bks in sorted(by_master.items()):
        lines.append(f"\n👩‍🎨 <b>{master_name}</b>")
        for b in bks:
            sl = utc_naive_to_local(b.starts_at, TZ)
            el = utc_naive_to_local(b.ends_at, TZ)
            status = "⏳" if b.status == "pending" else "✅"
            lines.append(
                f"  {status} {T.format_time(sl.time())}–{T.format_time(el.time())} "
                f"· {b.service.name} · {b.client.name or '—'}"
            )

    text = "\n".join(lines)
    if len(text) > 4000:
        text = text[:4000] + "\n…"

    await callback.message.edit_text(
        text,
        reply_markup=admin_kb.admin_panel_kb(),
        parse_mode="HTML",
    )


@router.callback_query(AdminCB.filter(F.action == "week"))
async def cb_admin_week(
    callback: CallbackQuery, session: AsyncSession
) -> None:
    await callback.answer()
    if not await crud.is_admin(session, callback.from_user.id):
        await callback.answer(T.NOT_ADMIN, show_alert=True)
        return

    now_local = datetime.now(TZ)
    today = now_local.date()
    week_start = datetime(today.year, today.month, today.day, tzinfo=TZ).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    week_end   = week_start + timedelta(days=7)

    bookings = await crud.get_week_bookings(session, week_start, week_end)

    # Group by day
    by_day: dict = {}
    for b in bookings:
        sl = utc_naive_to_local(b.starts_at, TZ)
        key = sl.date()
        by_day.setdefault(key, []).append(b)

    lines = [f"🗓 <b>{T.ADMIN_WEEK_HEADER}</b>\n"]
    for d in sorted(by_day.keys()):
        day_bookings = by_day[d]
        revenue = sum(b.service.price for b in day_bookings)
        lines.append(
            f"📅 <b>{T.format_date_long(d)}</b> — "
            f"{len(day_bookings)} зап. · {T.format_price(revenue)}"
        )

    if not by_day:
        lines.append("Записей нет.")

    await callback.message.edit_text(
        "\n".join(lines),
        reply_markup=admin_kb.admin_panel_kb(),
        parse_mode="HTML",
    )


@router.callback_query(AdminCB.filter(F.action == "pending"))
async def cb_admin_pending(
    callback: CallbackQuery, session: AsyncSession
) -> None:
    await callback.answer()
    if not await crud.is_admin(session, callback.from_user.id):
        await callback.answer(T.NOT_ADMIN, show_alert=True)
        return

    bookings = await crud.get_pending_bookings(session)
    if not bookings:
        await callback.message.edit_text(
            T.ADMIN_PENDING_EMPTY,
            reply_markup=admin_kb.admin_panel_kb(),
        )
        return

    await callback.message.edit_text(
        f"⏳ <b>Ожидают подтверждения: {len(bookings)}</b>",
        reply_markup=admin_kb.admin_panel_kb(),
        parse_mode="HTML",
    )
    for b in bookings:
        sl = utc_naive_to_local(b.starts_at, TZ)
        el = utc_naive_to_local(b.ends_at, TZ)
        username = f"@{b.client.tg_username}" if b.client.tg_username else "нет"
        text = T.ADMIN_NEW_BOOKING.format(
            short_code=b.short_code,
            client_name=b.client.name or "—",
            phone=b.client.phone or "—",
            username=username,
            service_name=b.service.name,
            price=T.format_price(b.service.price),
            duration=T.format_duration(b.service.duration_minutes),
            master_name=b.master.name,
            date_str=T.format_date_long(sl.date()),
            time_str=T.format_time(sl.time()),
            end_time_str=T.format_time(el.time()),
        )
        await callback.message.answer(
            text,
            reply_markup=admin_kb.new_booking_kb(b.id),
            parse_mode="HTML",
        )


# ─── Confirm / reject from admin chat ────────────────────────────────────────

@router.callback_query(AdminCB.filter(F.action == "confirm"))
async def cb_admin_confirm(
    callback: CallbackQuery,
    callback_data: AdminCB,
    session: AsyncSession,
    bot: Bot,
) -> None:
    await callback.answer()
    if not await crud.is_admin(session, callback.from_user.id):
        await callback.answer(T.NOT_ADMIN, show_alert=True)
        return

    booking = await crud.confirm_booking(session, callback_data.bid)
    if not booking:
        await callback.answer("Запись не найдена.", show_alert=True)
        return

    u = callback.from_user
    admin_name = f"@{u.username}" if u.username else (u.full_name or await crud.get_admin_name(session, u.id))
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.edit_text(
        callback.message.text + f"\n\n{T.ADMIN_CONFIRMED.format(admin_name=admin_name)}",
        parse_mode="HTML",
    )

    # Notify client
    sl = utc_naive_to_local(booking.starts_at, TZ)
    try:
        await bot.send_message(
            booking.client.tg_id,
            T.CLIENT_CONFIRMED_NOTICE.format(
                service_name=booking.service.name,
                master_name=booking.master.name,
                date_str=T.format_date_long(sl.date()),
                time_str=T.format_time(sl.time()),
            ),
            parse_mode="HTML",
        )
    except Exception as e:
        logger.warning("Could not notify client %s: %s", booking.client.tg_id, e)


@router.callback_query(AdminCB.filter(F.action == "reject"))
async def cb_admin_reject(
    callback: CallbackQuery,
    callback_data: AdminCB,
    session: AsyncSession,
) -> None:
    await callback.answer()
    if not await crud.is_admin(session, callback.from_user.id):
        await callback.answer(T.NOT_ADMIN, show_alert=True)
        return

    await callback.message.edit_reply_markup(
        reply_markup=admin_kb.reject_reason_kb(callback_data.bid)
    )


@router.callback_query(AdminCB.filter(F.action == "reason"))
async def cb_admin_reason(
    callback: CallbackQuery,
    callback_data: AdminCB,
    session: AsyncSession,
    bot: Bot,
) -> None:
    await callback.answer()
    if not await crud.is_admin(session, callback.from_user.id):
        await callback.answer(T.NOT_ADMIN, show_alert=True)
        return

    booking = await crud.cancel_booking(session, callback_data.bid, by_admin=True)
    if not booking:
        await callback.answer("Запись не найдена.", show_alert=True)
        return

    reason_label = T.REJECT_REASONS.get(callback_data.extra, callback_data.extra)
    u = callback.from_user
    admin_name = f"@{u.username}" if u.username else (u.full_name or await crud.get_admin_name(session, u.id))

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.edit_text(
        callback.message.text + f"\n\n{T.ADMIN_REJECTED.format(admin_name=admin_name, reason=reason_label)}",
        parse_mode="HTML",
    )

    # Notify client
    try:
        await bot.send_message(
            booking.client.tg_id,
            T.CLIENT_REJECTED_NOTICE.format(reason=reason_label),
            reply_markup=admin_kb.go_book_kb(),
            parse_mode="HTML",
        )
    except Exception as e:
        logger.warning("Could not notify client %s: %s", booking.client.tg_id, e)


# ─── Admin cancel booking (from panel) ───────────────────────────────────────

@router.callback_query(AdminCB.filter(F.action == "cancel"))
async def cb_admin_cancel_ask(
    callback: CallbackQuery,
    callback_data: AdminCB,
    session: AsyncSession,
) -> None:
    await callback.answer()
    if not await crud.is_admin(session, callback.from_user.id):
        await callback.answer(T.NOT_ADMIN, show_alert=True)
        return

    await callback.message.answer(
        "Отменить эту запись?",
        reply_markup=admin_kb.admin_cancel_confirm_kb(callback_data.bid),
    )


@router.callback_query(AdminCB.filter(F.action == "cancel_ok"))
async def cb_admin_cancel_confirm(
    callback: CallbackQuery,
    callback_data: AdminCB,
    session: AsyncSession,
    bot: Bot,
) -> None:
    await callback.answer()
    if not await crud.is_admin(session, callback.from_user.id):
        await callback.answer(T.NOT_ADMIN, show_alert=True)
        return

    booking = await crud.cancel_booking(session, callback_data.bid, by_admin=True)
    if not booking:
        await callback.message.edit_text("Запись не найдена.")
        return

    await callback.message.edit_text("✖️ Запись отменена.")

    # Notify client
    try:
        await bot.send_message(
            booking.client.tg_id,
            T.ADMIN_CANCELLED_CLIENT_NOTICE,
            reply_markup=admin_kb.go_book_kb(),
            parse_mode="HTML",
        )
    except Exception as e:
        logger.warning("Could not notify client %s: %s", booking.client.tg_id, e)


# ─── /export command ──────────────────────────────────────────────────────────

@router.message(Command("export"))
async def cmd_export(message: Message, session: AsyncSession) -> None:
    if not await crud.is_admin(session, message.from_user.id):
        await message.answer(T.NOT_ADMIN)
        return

    bookings = await crud.get_all_bookings_for_export(session)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "ID", "Код", "Клиент", "Телефон", "Telegram",
        "Услуга", "Мастер", "Начало (UTC)", "Конец (UTC)", "Статус",
    ])
    for b in bookings:
        writer.writerow([
            b.id,
            b.short_code,
            b.client.name or "",
            b.client.phone or "",
            f"@{b.client.tg_username}" if b.client.tg_username else "",
            b.service.name,
            b.master.name,
            b.starts_at.isoformat(),
            b.ends_at.isoformat(),
            b.status,
        ])

    output.seek(0)
    file_bytes = output.read().encode("utf-8-sig")  # BOM for Excel

    await message.answer_document(
        BufferedInputFile(file_bytes, filename="bookings.csv"),
        caption=T.EXPORT_CAPTION,
    )


# ─── Reminder callbacks ───────────────────────────────────────────────────────

@router.callback_query(ReminderCB.filter(F.action == "ok"))
async def cb_reminder_ok(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(T.REMINDER_OK_REPLY)


@router.callback_query(ReminderCB.filter(F.action == "cancel"))
async def cb_reminder_cancel_ask(
    callback: CallbackQuery, callback_data: ReminderCB, session: AsyncSession
) -> None:
    await callback.answer()
    booking = await crud.get_booking(session, callback_data.bid)
    if not booking:
        await callback.answer(T.OUTDATED_BUTTON, show_alert=True)
        return
    await callback.message.edit_reply_markup(
        reply_markup=reminder_cancel_confirm_kb(callback_data.bid)
    )


@router.callback_query(ReminderCB.filter(F.action == "cancel_ok"))
async def cb_reminder_cancel_confirm(
    callback: CallbackQuery,
    callback_data: ReminderCB,
    session: AsyncSession,
    bot: Bot,
) -> None:
    await callback.answer()
    booking = await crud.cancel_booking(session, callback_data.bid, by_admin=False)
    if not booking:
        await callback.message.edit_text(T.OUTDATED_BUTTON)
        return

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(T.CANCELLED_BY_CLIENT)

    if config.admin_chat_id:
        from services.slots import utc_naive_to_local
        sl = utc_naive_to_local(booking.starts_at, TZ)
        try:
            await bot.send_message(
                config.admin_chat_id,
                T.ADMIN_CANCELLED_BY_CLIENT.format(
                    client_name=booking.client.name or "—",
                    service_name=booking.service.name,
                    date_str=T.format_date_long(sl.date()),
                    time_str=T.format_time(sl.time()),
                ),
                parse_mode="HTML",
            )
        except Exception as e:
            logger.error("Admin notification failed: %s", e)
