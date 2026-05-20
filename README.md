# TG_Remind_bot

Telegram bot that reminds facts from an Obsidian knowledge base and checks knowledge with simple quizzes.

## Current MVP

- MySQL storage.
- Obsidian vault path is read from `.env`.
- On every bot restart, markdown notes are re-scanned and synced into `cards`.
- `/subscribe` and `/unsubscribe` manage daily reminders.
- `/language` switches RU/EN bot messages.
- `/fact` sends a random knowledge card.
- `/quiz` asks a question and scores the answer by keyword overlap.
- `/stats` shows quiz attempts and average score.

## Setup

```powershell
python -m venv venv
venv\Scripts\pip install -r requirements.txt
```

Create a MySQL database and user, then fill `.env`:

```env
BOT_TOKEN=123456:telegram-bot-token

MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=tg_remind_bot
MYSQL_PASSWORD=change_me
MYSQL_DATABASE=tg_remind_bot

KNOWLEDGE_BASE_PATH=D:\Programming
KNOWLEDGE_EXCLUDE_DIRS=.obsidian,Images
SYNC_ON_STARTUP=true

DEFAULT_LANGUAGE=ru
DAILY_SEND_TIME=09:00
TIMEZONE=Asia/Yekaterinburg
```

If `KNOWLEDGE_BASE_PATH` is not set, the bot uses the local `knowledge_base` folder inside the project.

## Run

```powershell
venv\Scripts\python -m app.bot
```

During startup the bot creates missing tables and syncs markdown files into MySQL.
