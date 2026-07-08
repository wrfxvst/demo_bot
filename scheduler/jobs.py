"""
APScheduler background jobs:
  - send_reminders_24h  — every 10 min
  - send_reminders_2h   — every 10 min
  - complete_past       — every hour
  - demo_cleanup        — daily at 04:00 local time
"""

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from aiogram import Bot

import texts as T
from config import config
from db.crud import (
    get_bookings_needing_reminder,
    mark_reminded,
    complete_past_bookings,
    cleanup_demo,
)
from keyboards.client_kb import reminder_kb
from services.slots import utc_naive_to_local

logger = logging.getLogger(__name__)
TZ = ZoneInfo(config.salon_tz)


async def send_reminders(bot: Bot, session_factory, field: str) -> None:
    """
    field: "24h" or "2h"
    Sends reminders for bookings whose starts_at falls within the target window.
    """
    now_utc = datetime.utcnow()

    if field == "24h":
        window_start = now_utc + timedelta(hours=23, minutes=50)
        window_end   = now_utc + timedelta(hours=24, minutes=10)
        template     = T.REMINDER_24H
    else:
        window_start = now_utc + timedelta(hours=1, minutes=50)
        window_end   = now_utc + timedelta(hours=2, minutes=10)
        template     = T.REMINDER_2H

    async with session_factory() as session:
        bookings = await get_bookings_needing_reminder(session, window_start, window_end, field)
        for b in bookings:
            sl = utc_naive_to_local(b.starts_at, TZ)
            text = template.format(
                time_str=T.format_time(sl.time()),
                service_name=b.service.name,
                master_name=b.master.name,
            )
            try:
                await bot.send_message(
                    b.client.tg_id,
                    text,
                    reply_markup=reminder_kb(b.id),
                    parse_mode="HTML",
                )
                await mark_reminded(session, b.id, field)
            except Exception as e:
                logger.warning("Reminder failed for client %s: %s", b.client.tg_id, e)


async def complete_past(session_factory) -> None:
    async with session_factory() as session:
        count = await complete_past_bookings(session)
        if count:
            logger.info("Marked %d bookings as completed", count)


async def demo_cleanup_job(session_factory) -> None:
    """Nightly: wipe demo data, recreate seed bookings."""
    if not config.demo_mode:
        return
    async with session_factory() as session:
        await cleanup_demo(session)
        logger.info("Demo data cleaned up")

    # Recreate seed bookings
    try:
        from seed import reseed_bookings
        await reseed_bookings()
        logger.info("Seed bookings recreated")
    except Exception as e:
        logger.error("Failed to reseed bookings: %s", e)


def setup_scheduler(scheduler: AsyncIOScheduler, bot: Bot, session_factory) -> None:
    scheduler.add_job(
        send_reminders,
        "interval",
        minutes=10,
        kwargs={"bot": bot, "session_factory": session_factory, "field": "24h"},
        id="reminder_24h",
        replace_existing=True,
    )
    scheduler.add_job(
        send_reminders,
        "interval",
        minutes=10,
        kwargs={"bot": bot, "session_factory": session_factory, "field": "2h"},
        id="reminder_2h",
        replace_existing=True,
    )
    scheduler.add_job(
        complete_past,
        "interval",
        hours=1,
        kwargs={"session_factory": session_factory},
        id="complete_past",
        replace_existing=True,
    )
    if config.demo_mode:
        scheduler.add_job(
            demo_cleanup_job,
            "cron",
            hour=4,
            minute=0,
            timezone=TZ,
            kwargs={"session_factory": session_factory},
            id="demo_cleanup",
            replace_existing=True,
        )
