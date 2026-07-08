import asyncio
import uuid
import logging
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select, update, delete, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from db.models import Settings, Service, Master, MasterSchedule, Client, Booking, Admin
from config import config

logger = logging.getLogger(__name__)

UTC = ZoneInfo("UTC")
booking_lock = asyncio.Lock()


# ─── Settings ────────────────────────────────────────────────────────────────

async def get_settings(session: AsyncSession) -> Settings | None:
    result = await session.execute(select(Settings).limit(1))
    return result.scalar_one_or_none()


# ─── Services ────────────────────────────────────────────────────────────────

async def get_active_services(session: AsyncSession) -> list[Service]:
    result = await session.execute(
        select(Service).where(Service.is_active == True).order_by(Service.sort_order)
    )
    return list(result.scalars().all())


async def get_service(session: AsyncSession, service_id: int) -> Service | None:
    return await session.get(Service, service_id)


# ─── Masters ─────────────────────────────────────────────────────────────────

async def get_active_masters(session: AsyncSession) -> list[Master]:
    result = await session.execute(
        select(Master).where(Master.is_active == True).order_by(Master.id)
    )
    return list(result.scalars().all())


async def get_master(session: AsyncSession, master_id: int) -> Master | None:
    return await session.get(Master, master_id)


async def get_masters_for_service(session: AsyncSession, service_id: int) -> list[Master]:
    from db.models import MasterService
    result = await session.execute(
        select(Master)
        .join(MasterService, MasterService.master_id == Master.id)
        .where(
            MasterService.service_id == service_id,
            Master.is_active == True,
        )
        .order_by(Master.id)
    )
    return list(result.scalars().all())


async def get_master_schedule_for_day(
    session: AsyncSession, master_id: int, weekday: int
) -> MasterSchedule | None:
    result = await session.execute(
        select(MasterSchedule).where(
            MasterSchedule.master_id == master_id,
            MasterSchedule.weekday == weekday,
        )
    )
    return result.scalar_one_or_none()


# ─── Active bookings for slot calculation ────────────────────────────────────

async def get_active_bookings_for_master_utc(
    session: AsyncSession,
    master_id: int,
    day_start_utc: datetime,  # naive UTC
    day_end_utc: datetime,    # naive UTC
) -> list[Booking]:
    """Return pending/confirmed bookings for a master that overlap a UTC day window."""
    result = await session.execute(
        select(Booking).where(
            Booking.master_id == master_id,
            Booking.status.in_(["pending", "confirmed"]),
            Booking.starts_at < day_end_utc,
            Booking.ends_at > day_start_utc,
        )
    )
    return list(result.scalars().all())


async def get_active_bookings_for_masters_utc(
    session: AsyncSession,
    master_ids: list[int],
    day_start_utc: datetime,
    day_end_utc: datetime,
) -> list[Booking]:
    """Same as above but for multiple masters at once (for 'any master' mode)."""
    result = await session.execute(
        select(Booking).where(
            Booking.master_id.in_(master_ids),
            Booking.status.in_(["pending", "confirmed"]),
            Booking.starts_at < day_end_utc,
            Booking.ends_at > day_start_utc,
        )
    )
    return list(result.scalars().all())


# ─── Clients ─────────────────────────────────────────────────────────────────

async def get_client_by_tg(session: AsyncSession, tg_id: int) -> Client | None:
    result = await session.execute(select(Client).where(Client.tg_id == tg_id))
    return result.scalar_one_or_none()


async def get_or_create_client(
    session: AsyncSession, tg_id: int, tg_username: str | None
) -> tuple[Client, bool]:
    """Returns (client, is_new). Does NOT commit."""
    client = await get_client_by_tg(session, tg_id)
    if client:
        if tg_username and client.tg_username != tg_username:
            client.tg_username = tg_username
        return client, False
    client = Client(tg_id=tg_id, tg_username=tg_username)
    session.add(client)
    await session.flush()
    return client, True


async def update_client(
    session: AsyncSession,
    client_id: int,
    name: str | None = None,
    phone: str | None = None,
) -> None:
    values: dict = {}
    if name is not None:
        values["name"] = name
    if phone is not None:
        values["phone"] = phone
    if values:
        await session.execute(
            update(Client).where(Client.id == client_id).values(**values)
        )


# ─── Booking creation (race-safe) ────────────────────────────────────────────

async def _check_conflicts(
    session: AsyncSession,
    master_id: int,
    starts_at: datetime,  # naive UTC
    ends_at: datetime,    # naive UTC
    exclude_booking_id: int | None = None,
) -> bool:
    q = select(Booking.id).where(
        Booking.master_id == master_id,
        Booking.status.in_(["pending", "confirmed"]),
        Booking.starts_at < ends_at,
        Booking.ends_at > starts_at,
    )
    if exclude_booking_id:
        q = q.where(Booking.id != exclude_booking_id)
    result = await session.execute(q)
    return result.first() is not None


async def create_booking_safe(
    session: AsyncSession,
    client_id: int,
    service_id: int,
    master_id: int,
    starts_at: datetime,   # naive UTC
    ends_at: datetime,     # naive UTC
    is_seed: bool = False,
    rescheduled_from: int | None = None,
) -> Booking | None:
    """Creates a booking inside a lock; returns None if slot is taken."""
    async with booking_lock:
        has_conflict = await _check_conflicts(session, master_id, starts_at, ends_at)
        if has_conflict:
            return None

        booking = Booking(
            short_code=uuid.uuid4().hex[:4].upper(),
            client_id=client_id,
            service_id=service_id,
            master_id=master_id,
            starts_at=starts_at,
            ends_at=ends_at,
            status="pending",
            is_seed=is_seed,
            rescheduled_from=rescheduled_from,
        )
        session.add(booking)
        await session.commit()
        await session.refresh(booking)
        return booking


# ─── Booking reads ───────────────────────────────────────────────────────────

async def get_booking(session: AsyncSession, booking_id: int) -> Booking | None:
    result = await session.execute(
        select(Booking)
        .options(
            selectinload(Booking.client),
            selectinload(Booking.service),
            selectinload(Booking.master),
        )
        .where(Booking.id == booking_id)
    )
    return result.scalar_one_or_none()


async def get_client_future_bookings(
    session: AsyncSession, client_id: int
) -> list[Booking]:
    now_utc = datetime.utcnow()
    result = await session.execute(
        select(Booking)
        .options(selectinload(Booking.service), selectinload(Booking.master))
        .where(
            Booking.client_id == client_id,
            Booking.starts_at > now_utc,
            Booking.status.in_(["pending", "confirmed"]),
        )
        .order_by(Booking.starts_at)
    )
    return list(result.scalars().all())


async def get_today_bookings(
    session: AsyncSession, day_start: datetime, day_end: datetime
) -> list[Booking]:
    result = await session.execute(
        select(Booking)
        .options(
            selectinload(Booking.client),
            selectinload(Booking.service),
            selectinload(Booking.master),
        )
        .where(
            Booking.starts_at >= day_start,
            Booking.starts_at < day_end,
            Booking.status.in_(["pending", "confirmed"]),
        )
        .order_by(Booking.master_id, Booking.starts_at)
    )
    return list(result.scalars().all())


async def get_week_bookings(
    session: AsyncSession, week_start: datetime, week_end: datetime
) -> list[Booking]:
    result = await session.execute(
        select(Booking)
        .options(selectinload(Booking.service), selectinload(Booking.master))
        .where(
            Booking.starts_at >= week_start,
            Booking.starts_at < week_end,
            Booking.status.in_(["pending", "confirmed", "completed"]),
        )
        .order_by(Booking.starts_at)
    )
    return list(result.scalars().all())


async def get_pending_bookings(session: AsyncSession) -> list[Booking]:
    result = await session.execute(
        select(Booking)
        .options(
            selectinload(Booking.client),
            selectinload(Booking.service),
            selectinload(Booking.master),
        )
        .where(
            Booking.starts_at > datetime.utcnow(),
            Booking.status == "pending",
        )
        .order_by(Booking.starts_at)
    )
    return list(result.scalars().all())


async def get_all_bookings_for_export(session: AsyncSession) -> list[Booking]:
    result = await session.execute(
        select(Booking)
        .options(
            selectinload(Booking.client),
            selectinload(Booking.service),
            selectinload(Booking.master),
        )
        .order_by(Booking.starts_at)
    )
    return list(result.scalars().all())


# ─── Booking mutations ───────────────────────────────────────────────────────

async def confirm_booking(session: AsyncSession, booking_id: int) -> Booking | None:
    booking = await get_booking(session, booking_id)
    if not booking:
        return None
    booking.status = "confirmed"
    await session.commit()
    return booking


async def cancel_booking(
    session: AsyncSession, booking_id: int, by_admin: bool = False
) -> Booking | None:
    booking = await get_booking(session, booking_id)
    if not booking:
        return None
    booking.status = "cancelled_by_admin" if by_admin else "cancelled_by_client"
    await session.commit()
    return booking


# ─── Reminders & maintenance ─────────────────────────────────────────────────

async def get_bookings_needing_reminder(
    session: AsyncSession,
    window_start: datetime,   # naive UTC
    window_end: datetime,     # naive UTC
    field: str,               # "24h" or "2h"
) -> list[Booking]:
    col = Booking.reminded_24h if field == "24h" else Booking.reminded_2h
    result = await session.execute(
        select(Booking)
        .options(selectinload(Booking.client), selectinload(Booking.service), selectinload(Booking.master))
        .where(
            Booking.status == "confirmed",
            Booking.starts_at >= window_start,
            Booking.starts_at < window_end,
            col == False,
        )
    )
    return list(result.scalars().all())


async def mark_reminded(
    session: AsyncSession, booking_id: int, field: str
) -> None:
    if field == "24h":
        await session.execute(
            update(Booking).where(Booking.id == booking_id).values(reminded_24h=True)
        )
    else:
        await session.execute(
            update(Booking).where(Booking.id == booking_id).values(reminded_2h=True)
        )
    await session.commit()


async def complete_past_bookings(session: AsyncSession) -> int:
    now = datetime.utcnow()
    result = await session.execute(
        update(Booking)
        .where(Booking.status == "confirmed", Booking.ends_at < now)
        .values(status="completed")
    )
    await session.commit()
    return result.rowcount


# ─── Demo mode cleanup ───────────────────────────────────────────────────────

async def cleanup_demo(session: AsyncSession) -> None:
    """Delete all non-seed bookings and clients; delete old seed bookings."""
    await session.execute(delete(Booking).where(Booking.is_seed == False))
    await session.execute(delete(Client).where(Client.is_seed == False))
    # Remove seed bookings that are now in the past
    now = datetime.utcnow()
    await session.execute(
        delete(Booking).where(Booking.is_seed == True, Booking.ends_at < now)
    )
    await session.commit()


# ─── Admins ──────────────────────────────────────────────────────────────────

async def is_admin(session: AsyncSession, tg_id: int) -> bool:
    result = await session.execute(select(Admin.id).where(Admin.tg_id == tg_id))
    return result.first() is not None


async def get_admin_name(session: AsyncSession, tg_id: int) -> str:
    result = await session.execute(select(Admin.name).where(Admin.tg_id == tg_id))
    row = result.first()
    return row[0] if row else "Администратор"


# ─── Least-busy master selection ─────────────────────────────────────────────

async def get_least_busy_master(
    session: AsyncSession,
    master_ids: list[int],
    day_start: datetime,
    day_end: datetime,
    starts_at: datetime,
    ends_at: datetime,
) -> int | None:
    """From master_ids, pick the one free at [starts_at, ends_at) with fewest bookings today."""
    bookings = await get_active_bookings_for_masters_utc(session, master_ids, day_start, day_end)

    busy_now: set[int] = set()
    load: dict[int, int] = {mid: 0 for mid in master_ids}

    for b in bookings:
        load[b.master_id] = load.get(b.master_id, 0) + 1
        # overlaps the requested slot?
        if b.starts_at < ends_at and b.ends_at > starts_at:
            busy_now.add(b.master_id)

    free_masters = [mid for mid in master_ids if mid not in busy_now]
    if not free_masters:
        return None

    return min(free_masters, key=lambda mid: load.get(mid, 0))
