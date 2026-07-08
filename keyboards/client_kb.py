from datetime import date, time as dtime
from zoneinfo import ZoneInfo

from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardRemove,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

import texts as T
from keyboards.callbacks import (
    ServiceCB, MasterCB, DateCB, TimeCB, BookCB, MyBookCB, ReminderCB,
)


# ─── Main reply keyboard ──────────────────────────────────────────────────────

def main_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=T.BTN_BOOK), KeyboardButton(text=T.BTN_MY)],
            [KeyboardButton(text=T.BTN_SERVICES), KeyboardButton(text=T.BTN_CONTACTS)],
        ],
        resize_keyboard=True,
    )


def remove_kb() -> ReplyKeyboardRemove:
    return ReplyKeyboardRemove()


def phone_share_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📱 Отправить мой номер", request_contact=True)],
            [KeyboardButton(text="✖️ Отмена")],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


# ─── Inline: service list ─────────────────────────────────────────────────────

def services_kb(services: list) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for svc in services:
        label = (
            f"{svc.name} · {T.format_price(svc.price)} · {T.format_duration(svc.duration_minutes)}"
        )
        builder.button(text=label, callback_data=ServiceCB(id=svc.id))
    builder.button(text="✖️ Отмена", callback_data=BookCB(action="cancel"))
    builder.adjust(1)
    return builder.as_markup()


# ─── Inline: master list ──────────────────────────────────────────────────────

def masters_kb(masters: list) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="👩‍🎨 Любой мастер", callback_data=MasterCB(id=0))
    for m in masters:
        builder.button(text=m.name, callback_data=MasterCB(id=m.id))
    builder.button(text="← Назад", callback_data=MasterCB(id=-1))
    builder.adjust(1)
    return builder.as_markup()


def single_master_kb(master) -> InlineKeyboardMarkup:
    """Used when only one master is available (auto-selected, but still shown)."""
    builder = InlineKeyboardBuilder()
    builder.button(text=f"👩‍🎨 {master.name}", callback_data=MasterCB(id=master.id))
    builder.button(text="← Назад", callback_data=MasterCB(id=-1))
    builder.adjust(1)
    return builder.as_markup()


# ─── Inline: date grid ────────────────────────────────────────────────────────

def dates_kb(
    available_dates: list[date],   # dates that have at least one slot
    all_dates: list[date],         # full horizon
    today: date,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    available_set = set(available_dates)
    for d in all_dates:
        label = T.format_date_btn(d, today)
        if d in available_set:
            builder.button(text=label, callback_data=DateCB(d=d.isoformat()))
        else:
            builder.button(text=f"·{label}·", callback_data=DateCB(d="none"))
    builder.button(text="← Назад", callback_data=DateCB(d="back"))
    builder.adjust(7)   # 7 per row for the calendar grid
    return builder.as_markup()


# ─── Inline: time grid ────────────────────────────────────────────────────────

def times_kb(slots: list[dtime]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for t in slots:
        builder.button(text=T.format_time(t), callback_data=TimeCB(t=T.format_time(t)))
    builder.button(text="← Назад", callback_data=TimeCB(t="back"))
    builder.adjust(4)   # 4 per row
    return builder.as_markup()


# ─── Inline: text-input cancel ────────────────────────────────────────────────

def cancel_only_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✖️ Отмена", callback_data=BookCB(action="cancel"))
    return builder.as_markup()


# ─── Inline: confirmation card ────────────────────────────────────────────────

def confirm_kb(has_saved_phone: bool) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Подтвердить запись", callback_data=BookCB(action="confirm"))
    if has_saved_phone:
        builder.button(text="📞 Изменить телефон", callback_data=BookCB(action="change_phone"))
    builder.button(text="← Назад", callback_data=BookCB(action="back"))
    builder.button(text="✖️ Отмена", callback_data=BookCB(action="cancel"))
    builder.adjust(1)
    return builder.as_markup()


# ─── Inline: my bookings ─────────────────────────────────────────────────────

def my_booking_card_kb(booking_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="🔁 Перенести",
        callback_data=MyBookCB(action="reschedule", bid=booking_id),
    )
    builder.button(
        text="✖️ Отменить",
        callback_data=MyBookCB(action="cancel", bid=booking_id),
    )
    builder.adjust(2)
    return builder.as_markup()


def cancel_confirm_kb(booking_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Да, отменить", callback_data=MyBookCB(action="cancel_ok", bid=booking_id))
    builder.button(text="← Нет", callback_data=MyBookCB(action="keep", bid=booking_id))
    builder.adjust(2)
    return builder.as_markup()


def go_book_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📅 Записаться", callback_data=BookCB(action="start"))
    return builder.as_markup()


# ─── Inline: reminder ────────────────────────────────────────────────────────

def reminder_kb(booking_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Приду", callback_data=ReminderCB(action="ok", bid=booking_id))
    builder.button(text="✖️ Отменить запись", callback_data=ReminderCB(action="cancel", bid=booking_id))
    builder.adjust(2)
    return builder.as_markup()


def reminder_cancel_confirm_kb(booking_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Да, отменить", callback_data=ReminderCB(action="cancel_ok", bid=booking_id))
    builder.button(text="← Нет", callback_data=ReminderCB(action="ok", bid=booking_id))
    builder.adjust(2)
    return builder.as_markup()
