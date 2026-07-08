from aiogram.filters.callback_data import CallbackData


class ServiceCB(CallbackData, prefix="svc"):
    id: int


class MasterCB(CallbackData, prefix="mst"):
    id: int   # 0 = "any master"


class DateCB(CallbackData, prefix="dat"):
    d: str    # "YYYY-MM-DD" | "back" | "none" (unavailable)


class TimeCB(CallbackData, prefix="tim", sep="|"):
    t: str    # "HH:MM" | "back"


class BookCB(CallbackData, prefix="bk"):
    action: str   # confirm | back | cancel | change_phone


class MyBookCB(CallbackData, prefix="mb"):
    action: str   # cancel | cancel_ok | reschedule
    bid: int = 0


class AdminCB(CallbackData, prefix="adm"):
    action: str   # confirm | reject | reason | today | week | pending | cancel | cancel_ok
    bid: int = 0
    extra: str = ""   # reason code or extra data


class ReminderCB(CallbackData, prefix="rem"):
    action: str   # ok | cancel | cancel_ok
    bid: int
