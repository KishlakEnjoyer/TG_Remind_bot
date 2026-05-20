from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _as_int(value: str | None, default: int) -> int:
    if not value:
        return default
    return int(value)


def _as_list(value: str | None, default: list[str]) -> list[str]:
    if value is None:
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    bot_token: str
    mysql_host: str
    mysql_port: int
    mysql_user: str
    mysql_password: str
    mysql_database: str
    knowledge_base_path: Path
    knowledge_exclude_dirs: list[str]
    sync_on_startup: bool
    default_language: str
    daily_send_time: str
    timezone: str


def load_settings() -> Settings:
    load_dotenv()

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError("BOT_TOKEN is not set in .env")

    default_language = os.getenv("DEFAULT_LANGUAGE", "ru").strip().lower()
    if default_language not in {"ru", "en"}:
        default_language = "ru"

    default_kb_path = Path.cwd() / "knowledge_base"

    return Settings(
        bot_token=bot_token,
        mysql_host=os.getenv("MYSQL_HOST", "localhost").strip(),
        mysql_port=_as_int(os.getenv("MYSQL_PORT"), 3306),
        mysql_user=os.getenv("MYSQL_USER", "tg_remind_bot").strip(),
        mysql_password=os.getenv("MYSQL_PASSWORD", "").strip(),
        mysql_database=os.getenv("MYSQL_DATABASE", "tg_remind_bot").strip(),
        knowledge_base_path=Path(os.getenv("KNOWLEDGE_BASE_PATH", str(default_kb_path))).expanduser(),
        knowledge_exclude_dirs=_as_list(
            os.getenv("KNOWLEDGE_EXCLUDE_DIRS"),
            [".obsidian", ".git", "Images"],
        ),
        sync_on_startup=_as_bool(os.getenv("SYNC_ON_STARTUP"), True),
        default_language=default_language,
        daily_send_time=os.getenv("DAILY_SEND_TIME", "09:00").strip(),
        timezone=os.getenv("TIMEZONE", "Asia/Yekaterinburg").strip(),
    )
