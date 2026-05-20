from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher

from app.config import load_settings
from app.db import Database
from app.handlers import create_router
from app.knowledge import sync_knowledge_base
from app.repository import Repository
from app.scheduler import setup_scheduler


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    settings = load_settings()
    db = Database(settings)
    await db.connect()
    await db.create_schema()

    if settings.sync_on_startup:
        synced_count = await sync_knowledge_base(db, settings)
        logging.getLogger(__name__).info("Startup knowledge sync cards: %s", synced_count)

    repository = Repository(db, settings)
    bot = Bot(settings.bot_token)
    dispatcher = Dispatcher()
    dispatcher.include_router(create_router(repository))
    scheduler = setup_scheduler(bot, repository, settings)

    try:
        await dispatcher.start_polling(bot)
    finally:
        scheduler.shutdown(wait=False)
        await bot.session.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
