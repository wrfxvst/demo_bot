"""
Seed script: creates DB schema and fills initial data.

Run with:  python seed.py

Idempotent: safe to run multiple times.
`reseed_bookings()` is also called by the nightly demo cleanup job.
"""

import asyncio
import logging
import os
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

from sqlalchemy import select, delete

from config import config
from db.engine import engine, AsyncSessionLocal, init_db
from db.models import (
    Base, Settings, Service, Master, MasterService, MasterSchedule,
    Client, Booking, Admin,
)
from services.slots import local_time_to_utc

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

TZ = ZoneInfo(config.salon_tz)

# ─── Seed data definitions ───────────────────────────────────────────────────

SETTINGS_DATA = {
    "salon_name": "Пример Studio",
    "address":    "ул. Примерная, 1, Москва",
    "phone":      "+7 495 000-00-00",
    "maps_url":   "https://yandex.ru/maps/",
    "work_start": "10:00",
    "work_end":   "20:00",
    "slot_step_minutes":     30,
    "booking_horizon_days":  14,
    "min_lead_minutes":      60,
    "about_text": "Пример Studio — уютный салон красоты в центре города.",
    "faq_text":   "Запись через бота. Отмена за 2 часа до визита.",
}

SERVICES_DATA = [
    {"name": "Женская стрижка",      "duration_minutes": 60,  "price": 2500, "sort_order": 1},
    {"name": "Маникюр с покрытием",  "duration_minutes": 90,  "price": 3000, "sort_order": 2},
    {"name": "Окрашивание",          "duration_minutes": 180, "price": 7000, "sort_order": 3},
    {"name": "Мужская стрижка",      "duration_minutes": 45,  "price": 1500, "sort_order": 4},
    {"name": "Укладка",              "duration_minutes": 45,  "price": 2000, "sort_order": 5},
]

MASTERS_DATA = [
    {"name": "Анна"},
    {"name": "Мария"},
    {"name": "Виктория"},
]

# Which services each master provides (by index into SERVICES_DATA)
MASTER_SERVICES = {
    "Анна":     [0, 2, 4],   # Женская стрижка, Окрашивание, Укладка
    "Мария":    [0, 1, 4],   # Женская стрижка, Маникюр, Укладка
    "Виктория": [0, 3, 4],   # Женская стрижка, Мужская стрижка, Укладка
}

# Weekday schedules: 0=Mon … 6=Sun
# Format: {weekday: (start, end) or None for day-off}
MASTER_SCHEDULES = {
    "Анна": {
        0: ("10:00", "19:00"),
        1: ("10:00", "19:00"),
        2: ("10:00", "19:00"),
        3: ("10:00", "19:00"),
        4: ("10:00", "19:00"),
        5: ("10:00", "19:00"),
        6: None,               # Sunday off
    },
    "Мария": {
        0: None,               # Monday off
        1: ("10:00", "19:00"),
        2: ("10:00", "19:00"),
        3: ("10:00", "19:00"),
        4: ("10:00", "19:00"),
        5: ("10:00", "19:00"),
        6: None,               # Sunday off
    },
    "Виктория": {
        0: ("12:00", "20:00"),
        1: ("12:00", "20:00"),
        2: ("12:00", "20:00"),
        3: ("12:00", "20:00"),
        4: ("12:00", "20:00"),
        5: None,               # Saturday off
        6: None,               # Sunday off
    },
}

# Fictional clients for seed bookings
SEED_CLIENTS = [
    {"name": "Юлия Иванова",    "phone": "+79211234567", "tg_id": 1000001},
    {"name": "Ксения Борисова", "phone": "+79161234568", "tg_id": 1000002},
    {"name": "Олег Петров",     "phone": "+79031234569", "tg_id": 1000003},
    {"name": "Светлана Козлова","phone": "+79501234570", "tg_id": 1000004},
    {"name": "Алексей Смирнов", "phone": "+79261234571", "tg_id": 1000005},
]

# Seed bookings: (client_index, master_name, service_name, days_from_now, local_time)
SEED_BOOKINGS_TEMPLATE = [
    (0, "Анна",     "Женская стрижка",     1, time(11, 0)),
    (1, "Мария",    "Маникюр с покрытием", 2, time(14, 0)),
    (2, "Виктория", "Мужская стрижка",     1, time(13, 0)),
    (3, "Анна",     "Окрашивание",         3, time(12, 0)),
    (4, "Виктория", "Мужская стрижка",     2, time(15, 30)),
]


# ─── Helpers ─────────────────────────────────────────────────────────────────

import uuid

def _short_code() -> str:
    return uuid.uuid4().hex[:4].upper()


def _find_workday(start_date, days_offset: int, master_name: str) -> "date":
    """Find a real workday for a master starting from start_date + days_offset."""
    from datetime import date
    d = start_date + timedelta(days=days_offset)
    schedule = MASTER_SCHEDULES[master_name]
    for _ in range(14):
        wd = d.weekday()
        if schedule.get(wd) is not None:
            return d
        d += timedelta(days=1)
    return start_date + timedelta(days=days_offset)  # fallback


# ─── Main seed logic ─────────────────────────────────────────────────────────

async def seed_all() -> None:
    await init_db()

    async with AsyncSessionLocal() as session:
        # ── Settings ──────────────────────────────────────────────────
        result = await session.execute(select(Settings).limit(1))
        if not result.scalar_one_or_none():
            session.add(Settings(**SETTINGS_DATA))
            logger.info("Settings created")

        # ── Services ──────────────────────────────────────────────────
        result = await session.execute(select(Service))
        existing_services = {s.name: s for s in result.scalars().all()}

        service_objs: list[Service] = []
        for sdata in SERVICES_DATA:
            if sdata["name"] not in existing_services:
                svc = Service(**sdata, is_active=True)
                session.add(svc)
                existing_services[sdata["name"]] = svc
                logger.info("Service created: %s", sdata["name"])
            service_objs.append(existing_services[sdata["name"]])

        await session.flush()

        # ── Masters ───────────────────────────────────────────────────
        result = await session.execute(select(Master))
        existing_masters = {m.name: m for m in result.scalars().all()}

        master_objs: dict[str, Master] = {}
        for mdata in MASTERS_DATA:
            if mdata["name"] not in existing_masters:
                m = Master(**mdata, is_active=True)
                session.add(m)
                existing_masters[mdata["name"]] = m
                logger.info("Master created: %s", mdata["name"])
            master_objs[mdata["name"]] = existing_masters[mdata["name"]]

        await session.flush()

        # ── MasterService links ───────────────────────────────────────
        result = await session.execute(select(MasterService))
        existing_links = {(lnk.master_id, lnk.service_id) for lnk in result.scalars().all()}

        for master_name, svc_indices in MASTER_SERVICES.items():
            master = master_objs[master_name]
            for idx in svc_indices:
                svc = service_objs[idx]
                if (master.id, svc.id) not in existing_links:
                    session.add(MasterService(master_id=master.id, service_id=svc.id))
                    existing_links.add((master.id, svc.id))

        # ── MasterSchedule ────────────────────────────────────────────
        result = await session.execute(select(MasterSchedule))
        existing_schedules = {(s.master_id, s.weekday) for s in result.scalars().all()}

        for master_name, weekday_map in MASTER_SCHEDULES.items():
            master = master_objs[master_name]
            for weekday, hours in weekday_map.items():
                if (master.id, weekday) not in existing_schedules:
                    if hours is None:
                        session.add(MasterSchedule(
                            master_id=master.id,
                            weekday=weekday,
                            is_day_off=True,
                        ))
                    else:
                        session.add(MasterSchedule(
                            master_id=master.id,
                            weekday=weekday,
                            start=hours[0],
                            end=hours[1],
                            is_day_off=False,
                        ))

        # ── Admin ─────────────────────────────────────────────────────
        if config.admin_tg_id:
            result = await session.execute(select(Admin).where(Admin.tg_id == config.admin_tg_id))
            if not result.scalar_one_or_none():
                session.add(Admin(tg_id=config.admin_tg_id, name="Администратор"))
                logger.info("Admin created: tg_id=%s", config.admin_tg_id)

        # ── Seed clients ──────────────────────────────────────────────
        result = await session.execute(select(Client).where(Client.is_seed == True))
        existing_seed_clients = {c.tg_id: c for c in result.scalars().all()}

        client_objs: list[Client] = []
        for cdata in SEED_CLIENTS:
            if cdata["tg_id"] not in existing_seed_clients:
                c = Client(
                    tg_id=cdata["tg_id"],
                    name=cdata["name"],
                    phone=cdata["phone"],
                    is_seed=True,
                )
                session.add(c)
                existing_seed_clients[cdata["tg_id"]] = c
                logger.info("Seed client created: %s", cdata["name"])
            client_objs.append(existing_seed_clients[cdata["tg_id"]])

        await session.commit()

        # Store for booking creation
        for i, cdata in enumerate(SEED_CLIENTS):
            client_objs[i] = existing_seed_clients[cdata["tg_id"]]

    # ── Seed bookings ─────────────────────────────────────────────────────────
    await _create_seed_bookings(master_objs, service_objs, client_objs)


async def _create_seed_bookings(
    master_objs: dict[str, "Master"],
    service_objs: list["Service"],
    client_objs: list["Client"],
) -> None:
    """Create fresh seed bookings for upcoming workdays."""
    today = datetime.now(TZ).date()

    async with AsyncSessionLocal() as session:
        # Remove outdated seed bookings (past)
        now = datetime.utcnow()
        await session.execute(
            delete(Booking).where(Booking.is_seed == True, Booking.ends_at < now)
        )
        await session.commit()

        # Fetch service objects by name (they may have been just created)
        result = await session.execute(select(Service))
        svc_by_name = {s.name: s for s in result.scalars().all()}
        result = await session.execute(select(Master))
        master_by_name = {m.name: m for m in result.scalars().all()}
        result = await session.execute(select(Client).where(Client.is_seed == True))
        client_by_tg = {c.tg_id: c for c in result.scalars().all()}

        # Check which seed bookings already exist (by master+starts_at)
        result = await session.execute(select(Booking).where(Booking.is_seed == True))
        existing_seed = {(b.master_id, b.starts_at) for b in result.scalars().all()}

        for client_idx, master_name, svc_name, days_offset, local_t in SEED_BOOKINGS_TEMPLATE:
            tg_id = SEED_CLIENTS[client_idx]["tg_id"]
            client = client_by_tg.get(tg_id)
            master = master_by_name.get(master_name)
            service = svc_by_name.get(svc_name)
            if not client or not master or not service:
                continue

            target_date = _find_workday(today, days_offset, master_name)
            starts_utc = local_time_to_utc(target_date, local_t, TZ)
            ends_utc   = starts_utc + timedelta(minutes=service.duration_minutes)

            if (master.id, starts_utc) in existing_seed:
                continue  # already exists

            booking = Booking(
                short_code=_short_code(),
                client_id=client.id,
                service_id=service.id,
                master_id=master.id,
                starts_at=starts_utc,
                ends_at=ends_utc,
                status="confirmed",
                is_seed=True,
            )
            session.add(booking)
            logger.info(
                "Seed booking: %s · %s · %s %s",
                master_name, svc_name, target_date, local_t,
            )

        await session.commit()


async def reseed_bookings() -> None:
    """Called by demo cleanup job to recreate seed bookings."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Master))
        master_objs = {m.name: m for m in result.scalars().all()}
        result = await session.execute(select(Service))
        service_objs = list(result.scalars().all())
        result = await session.execute(select(Client).where(Client.is_seed == True))
        client_objs = list(result.scalars().all())

    await _create_seed_bookings(master_objs, service_objs, client_objs)


if __name__ == "__main__":
    asyncio.run(seed_all())
    print("✅ Seed complete. Run: python bot.py")
