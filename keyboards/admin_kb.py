from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

import texts as T
from keyboards.callbacks import AdminCB


def new_booking_kb(booking_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Подтвердить", callback_data=AdminCB(action="confirm", bid=booking_id))
    builder.button(text="✖️ Отклонить",   callback_data=AdminCB(action="reject",  bid=booking_id))
    builder.adjust(2)
    return builder.as_markup()


def reject_reason_kb(booking_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for code, label in T.REJECT_REASONS.items():
        builder.button(
            text=label,
            callback_data=AdminCB(action="reason", bid=booking_id, extra=code),
        )
    builder.adjust(1)
    return builder.as_markup()


def admin_panel_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📋 Сегодня",           callback_data=AdminCB(action="today"))
    builder.button(text="🗓 Неделя",             callback_data=AdminCB(action="week"))
    builder.button(text="⏳ Неподтверждённые",   callback_data=AdminCB(action="pending"))
    builder.adjust(1)
    return builder.as_markup()


def admin_booking_action_kb(booking_id: int) -> InlineKeyboardMarkup:
    """Actions available for a booking in the admin panel view."""
    builder = InlineKeyboardBuilder()
    builder.button(
        text="✖️ Отменить запись",
        callback_data=AdminCB(action="cancel", bid=booking_id),
    )
    return builder.as_markup()


def admin_cancel_confirm_kb(booking_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Да, отменить", callback_data=AdminCB(action="cancel_ok", bid=booking_id))
    builder.button(text="← Нет",       callback_data=AdminCB(action="pending"))
    builder.adjust(2)
    return builder.as_markup()


def go_book_kb() -> InlineKeyboardMarkup:
    """Sent to client after admin rejection, linking them back to booking."""
    from keyboards.callbacks import BookCB
    builder = InlineKeyboardBuilder()
    builder.button(text="📅 Записаться", callback_data=BookCB(action="start"))
    return builder.as_markup()
