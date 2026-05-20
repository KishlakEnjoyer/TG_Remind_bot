from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import Settings
from app.messages import fact_text
from app.repository import Repository

logger = logging.getLogger(__name__)


async def send_daily_cards(bot: Bot, repository: Repository) -> None:
    users = await repository.get_subscribed_users()
    for user in users:
        card = await repository.get_random_card(user.language, user.id, prefer_new=True)
        if card is None:
            continue
        try:
            await bot.send_message(user.tg_id, fact_text(card, user.language))
            await repository.mark_delivered(user.id, card.id)
        except Exception:
            logger.exception("Failed to send daily card to tg_id=%s", user.tg_id)


def setup_scheduler(bot: Bot, repository: Repository, settings: Settings) -> AsyncIOScheduler:
    timezone = ZoneInfo(settings.timezone)
    scheduler = AsyncIOScheduler(timezone=timezone)

    hour, minute = _parse_send_time(settings.daily_send_time)
    scheduler.add_job(
        send_daily_cards,
        trigger="cron",
        hour=hour,
        minute=minute,
        args=(bot, repository),
        id="daily_cards",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Daily scheduler started at %02d:%02d %s", hour, minute, settings.timezone)
    return scheduler


def _parse_send_time(value: str) -> tuple[int, int]:
    try:
        parsed = datetime.strptime(value, "%H:%M")
    except ValueError:
        return 9, 0
    return parsed.hour, parsed.minute
