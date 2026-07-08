"""
Slot-availability logic.

All inputs/outputs use naive UTC datetimes for DB comparison and
local datetime.time values for display.
"""

from datetime import date, time, datetime, timedelta
from zoneinfo import ZoneInfo


def _time_from_str(s: str) -> time:
    h, m = map(int, s.split(":"))
    return time(h, m)


def get_master_slots(
    *,
    master_start: str | None,   # "HH:MM" in local TZ
    master_end: str | None,     # "HH:MM" in local TZ
    is_day_off: bool,
    salon_work_start: str,      # "HH:MM"
    salon_work_end: str,        # "HH:MM"
    service_duration: int,      # minutes
    slot_step: int,             # minutes
    target_date: date,          # local date
    tz: ZoneInfo,
    existing_bookings: list[tuple[datetime, datetime]],  # (starts_at, ends_at) naive UTC
    min_lead_minutes: int,
    now_utc: datetime,          # naive UTC
) -> list[time]:                # local times of available slot starts
    """Return available slot start-times for ONE master on target_date."""

    if is_day_off or not master_start or not master_end:
        return []

    # Effective work window = intersection of master hours and salon hours
    eff_start_t = max(_time_from_str(master_start), _time_from_str(salon_work_start))
    eff_end_t   = min(_time_from_str(master_end),   _time_from_str(salon_work_end))

    if eff_start_t >= eff_end_t:
        return []

    # Convert to aware local datetimes, then to naive UTC for comparisons
    eff_start_local = datetime.combine(target_date, eff_start_t, tzinfo=tz)
    eff_end_local   = datetime.combine(target_date, eff_end_t,   tzinfo=tz)

    min_lead_cutoff = now_utc + timedelta(minutes=min_lead_minutes)

    service_td = timedelta(minutes=service_duration)
    step_td    = timedelta(minutes=slot_step)

    slots: list[time] = []
    current = eff_start_local

    while current + service_td <= eff_end_local:
        slot_start_utc = current.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
        slot_end_utc   = (current + service_td).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)

        # Skip slots that are too soon
        if slot_start_utc < min_lead_cutoff:
            current += step_td
            continue

        # Check overlap with any existing booking
        overlaps = any(
            slot_start_utc < b_end and b_start < slot_end_utc
            for b_start, b_end in existing_bookings
        )

        if not overlaps:
            slots.append(current.time())

        current += step_td

    return slots


def merge_slots(slot_lists: list[list[time]]) -> list[time]:
    """Union of multiple master slot lists, sorted."""
    merged = set()
    for lst in slot_lists:
        merged.update(lst)
    return sorted(merged)


def day_utc_bounds(local_date: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Return (start_utc_naive, end_utc_naive) for a local calendar day."""
    start = datetime.combine(local_date, time(0, 0), tzinfo=tz).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    end   = datetime.combine(local_date + timedelta(days=1), time(0, 0), tzinfo=tz).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    return start, end


def local_time_to_utc(local_date: date, local_time: time, tz: ZoneInfo) -> datetime:
    """Convert a local date+time to naive UTC datetime."""
    local_dt = datetime.combine(local_date, local_time, tzinfo=tz)
    return local_dt.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


def utc_naive_to_local(utc_dt: datetime, tz: ZoneInfo) -> datetime:
    """Attach UTC zone to a naive datetime, then convert to local."""
    return utc_dt.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
