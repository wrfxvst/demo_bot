"""
Entry point: python bot.py
"""

import asyncio
import logging
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ErrorEvent
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from config import config
from db.engine import init_db, AsyncSessionLocal
from handlers import all_routers
from scheduler.jobs import setup_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


# ─── DB session middleware ────────────────────────────────────────────────────

from aiogram import BaseMiddleware
from typing import Callable, Any, Awaitable
from aiogram.types import TelegramObject


class DbSessionMiddleware(BaseMiddleware):
    def __init__(self, session_factory):
        self.session_factory = session_factory

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        async with self.session_factory() as session:
            data["session"] = session
            return await handler(event, data)


# ─── Main ────────────────────────────────────────────────────────────────────

async def main() -> None:
    if not config.bot_token:
        raise RuntimeError("BOT_TOKEN is not set in .env")

    await init_db()

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    dp = Dispatcher(storage=MemoryStorage())

    # Inject DB session into every update
    dp.update.middleware(DbSessionMiddleware(AsyncSessionLocal))

    # Register all routers
    for router in all_routers:
        dp.include_router(router)

    # Global error handler
    @dp.error()
    async def error_handler(event: ErrorEvent) -> None:
        logger.exception("Unhandled error: %s", event.exception)
        update = event.update
        try:
            if update.message:
                await update.message.answer(
                    "Что-то пошло не так 😔 Попробуйте ещё раз — /start"
                )
            elif update.callback_query:
                await update.callback_query.answer(
                    "Что-то пошло не так 😔", show_alert=True
                )
        except Exception:
            pass

    # Scheduler
    scheduler = AsyncIOScheduler()
    setup_scheduler(scheduler, bot, AsyncSessionLocal)
    scheduler.start()

    logger.info(
        "Starting bot (demo_mode=%s, admin_chat=%s)",
        config.demo_mode,
        config.admin_chat_id,
    )

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        scheduler.shutdown()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
