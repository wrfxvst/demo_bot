"""
All user-facing strings in Russian.
Use .format(**kwargs) to fill in placeholders.
"""

from datetime import date, time as dtime
from zoneinfo import ZoneInfo

# ─── Date/time helpers ───────────────────────────────────────────────────────

MONTHS_GEN = [
    "", "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]
WEEKDAYS_RU = [
    "понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье",
]
WEEKDAYS_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def format_date_long(d: date) -> str:
    """'пятница, 10 июля'"""
    return f"{WEEKDAYS_RU[d.weekday()]}, {d.day} {MONTHS_GEN[d.month]}"


def format_date_btn(d: date, today: date) -> str:
    """Button label: 'Сегодня' / 'Завтра' / 'Чт 9'"""
    from datetime import timedelta
    if d == today:
        return "Сегодня"
    if d == today + timedelta(days=1):
        return "Завтра"
    return f"{WEEKDAYS_SHORT[d.weekday()]} {d.day}"


def format_time(t: dtime) -> str:
    return f"{t.hour:02d}:{t.minute:02d}"


def format_duration(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} мин"
    hours = minutes / 60
    if hours == int(hours):
        return f"{int(hours)} ч"
    return f"{hours:.1f} ч".replace(".", ",")


def format_price(price: int) -> str:
    """2500 → '2 500 ₽'"""
    return f"{price:,} ₽".replace(",", "\u00a0")  # narrow no-break space


# ─── Reply-keyboard button labels (used in filters) ──────────────────────────

BTN_BOOK     = "📅 Записаться"
BTN_MY       = "🗓 Мои записи"
BTN_SERVICES = "💇 Услуги и цены"
BTN_CONTACTS = "📍 Адрес и контакты"

# ─── Welcome ─────────────────────────────────────────────────────────────────

DEMO_BANNER = "🎭 <b>Это демо-бот:</b> можно смело нажимать всё, записи не настоящие.\n\n"

WELCOME = (
    "Добро пожаловать в <b>{salon_name}</b>! 🌸\n"
    "Записывайтесь на услуги за пару минут."
)

MAIN_MENU = "Чем могу помочь?"

# ─── Booking flow ────────────────────────────────────────────────────────────

CHOOSE_SERVICE = "Выберите услугу:"
CHOOSE_MASTER  = "Выберите мастера:"
CHOOSE_DATE    = "Выберите дату:"
CHOOSE_TIME    = "Выберите удобное время:"

NO_MASTERS     = "К сожалению, для этой услуги нет доступных мастеров. Выберите другую:"
NO_DATES       = "Нет свободных слотов в ближайшие {days} дн. Попробуйте другую услугу или мастера."
NO_SLOTS       = "На этот день нет свободного времени. Выберите другой день:"
SLOT_TAKEN     = (
    "Ой, это время только что заняли 🙈\n"
    "Выберите другое:"
)

ENTER_NAME  = "👤 Как к вам обращаться?\n\nВведите имя:"
ENTER_PHONE = (
    "📱 Оставьте номер телефона.\n\n"
    "Нажмите кнопку ниже или введите вручную:"
)
PHONE_INVALID = "Не похоже на номер телефона.\nПример: +7 921 123-45-67"
NAME_TOO_LONG = "Имя слишком длинное — обрезал до 200 символов."

CONFIRM_CARD = (
    "Проверьте данные:\n\n"
    "💇 <b>{service_name}</b> · {price} · {duration}\n"
    "👩‍🎨 Мастер: <b>{master_name}</b>\n"
    "📅 {date_str}, {time_str}\n"
    "👤 {client_name}\n"
    "📞 {phone}"
)
CONFIRM_EXISTING_PHONE = "\n\n<i>Телефон сохранён с прошлого раза.</i>"

BOOKING_SUCCESS = (
    "✅ Готово! Вы записаны.\n\n"
    "💇 {service_name}\n"
    "👩‍🎨 {master_name}\n"
    "📅 {date_str}, {time_str}\n\n"
    "Напомним за сутки и за 2 часа. Если планы изменятся — "
    "отмените в разделе «Мои записи», это займёт 10 секунд."
)

CANCELLED_BY_CLIENT = "Запись отменена."
CANCEL_CONFIRM_Q = (
    "Отменить запись?\n\n"
    "💇 {service_name} · {date_str}, {time_str}"
)

# ─── My bookings ─────────────────────────────────────────────────────────────

NO_BOOKINGS      = "У вас пока нет предстоящих записей."
MY_BOOKING_CARD  = (
    "📅 <b>{date_str}, {time_str}</b>\n"
    "💇 {service_name}\n"
    "👩‍🎨 {master_name}\n"
    "Статус: {status}"
)
STATUS_PENDING   = "⏳ ждёт подтверждения"
STATUS_CONFIRMED = "✅ подтверждена"

RESCHEDULE_HEADER = (
    "🔁 Перенос записи:\n"
    "💇 {service_name} · {master_name}\n\n"
    "Выберите новую дату:"
)
RESCHEDULE_SUCCESS = (
    "🔁 Перенос оформлен.\n\n"
    "Было: {old_date}, {old_time}\n"
    "Стало: {new_date}, {new_time}"
)

# ─── Reminders ───────────────────────────────────────────────────────────────

REMINDER_24H = (
    "⏰ Напоминаем: <b>завтра в {time_str}</b> у вас {service_name} у {master_name}.\n\n"
    "Всё в силе?"
)
REMINDER_2H = (
    "⏰ Напоминаем: <b>сегодня в {time_str}</b> у вас {service_name} у {master_name}.\n\n"
    "Всё в силе?"
)
REMINDER_OK_REPLY = "Отлично, ждём вас! 🌸"

# ─── Admin notifications ─────────────────────────────────────────────────────

ADMIN_NEW_BOOKING = (
    "🆕 <b>Новая запись #{short_code}</b>\n"
    "👤 {client_name}, {phone} (@{username})\n"
    "💇 {service_name} · {price} · {duration}\n"
    "👩‍🎨 Мастер: {master_name}\n"
    "📅 {date_str}, {time_str}–{end_time_str}"
)
ADMIN_CONFIRMED     = "✅ Подтверждена · {admin_name}"
ADMIN_REJECTED      = "✖️ Отклонена · {admin_name} · {reason}"
ADMIN_CANCELLED_BY_CLIENT = (
    "❌ Клиент отменил запись:\n"
    "👤 {client_name} · 💇 {service_name} · 📅 {date_str}, {time_str}"
)
ADMIN_RESCHEDULED = (
    "🔁 Перенос:\n"
    "👤 {client_name} · 💇 {service_name}\n"
    "Было: {old_date}, {old_time}\n"
    "Стало: {new_date}, {new_time}"
)

REJECT_REASON_PROMPT  = "Выберите причину отклонения:"
REJECT_REASONS = {
    "no_master":   "Нет мастера",
    "tech":        "Технические причины",
    "other":       "Другое",
}

CLIENT_CONFIRMED_NOTICE = (
    "✅ Ваша запись подтверждена!\n\n"
    "💇 {service_name}\n"
    "👩‍🎨 {master_name}\n"
    "📅 {date_str}, {time_str}\n\n"
    "Ждём вас! 🌸"
)
CLIENT_REJECTED_NOTICE = (
    "К сожалению, вашу запись пришлось отменить.\n"
    "Причина: {reason}\n\n"
    "Вы можете выбрать другое удобное время:"
)
ADMIN_CANCELLED_CLIENT_NOTICE = (
    "Ваша запись была отменена администратором.\n\n"
    "Если хотите — запишитесь на другое время:"
)

NOT_ADMIN        = "Недостаточно прав."
OUTDATED_BUTTON  = "Эта кнопка устарела. Откройте меню: /start"

# ─── Admin panel ─────────────────────────────────────────────────────────────

ADMIN_PANEL_HEADER = "🔧 Панель администратора"
ADMIN_TODAY_EMPTY  = "На сегодня записей нет."
ADMIN_WEEK_HEADER  = "📊 Записи на неделю:"
ADMIN_PENDING_EMPTY = "Нет ожидающих подтверждения записей."
EXPORT_CAPTION     = "📊 Все записи в формате CSV."

# ─── Info ────────────────────────────────────────────────────────────────────

PRICE_LIST_HEADER = "💇 <b>Услуги и цены</b>\n"
PRICE_LINE        = "• {name} — {price}, {duration}\n"

CONTACTS_TEXT = (
    "📍 <b>{salon_name}</b>\n\n"
    "🏠 {address}\n"
    "📞 {phone}\n"
    "⏰ Работаем: {work_start}–{work_end}"
)

# ─── Errors / fallbacks ──────────────────────────────────────────────────────

UNKNOWN_MESSAGE = "Я бот записи, лучше всего понимаю кнопки 🙂\n\nВот меню:"
ERROR_GENERIC   = "Что-то пошло не так 😔 Попробуйте ещё раз — /start"
CANCELLED       = "Окей, отменил. Возвращаю в меню."
