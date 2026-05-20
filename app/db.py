from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

import aiomysql

from app.config import Settings


class Database:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._pool: aiomysql.Pool | None = None

    async def connect(self) -> None:
        self._pool = await aiomysql.create_pool(
            host=self._settings.mysql_host,
            port=self._settings.mysql_port,
            user=self._settings.mysql_user,
            password=self._settings.mysql_password,
            db=self._settings.mysql_database,
            charset="utf8mb4",
            autocommit=False,
            minsize=1,
            maxsize=10,
        )

    async def close(self) -> None:
        if self._pool is None:
            return
        self._pool.close()
        await asyncio.wait_for(self._pool.wait_closed(), timeout=5)

    def _require_pool(self) -> aiomysql.Pool:
        if self._pool is None:
            raise RuntimeError("Database is not connected")
        return self._pool

    async def execute(self, sql: str, params: Iterable[Any] | None = None) -> int:
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(sql, tuple(params or ()))
                await conn.commit()
                return cur.rowcount

    async def executemany(self, sql: str, params: Iterable[Iterable[Any]]) -> int:
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.executemany(sql, [tuple(item) for item in params])
                await conn.commit()
                return cur.rowcount

    async def fetchone(self, sql: str, params: Iterable[Any] | None = None) -> dict[str, Any] | None:
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.cursor(aiomysql.DictCursor) as cur:
                await cur.execute(sql, tuple(params or ()))
                return await cur.fetchone()

    async def fetchall(self, sql: str, params: Iterable[Any] | None = None) -> list[dict[str, Any]]:
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.cursor(aiomysql.DictCursor) as cur:
                await cur.execute(sql, tuple(params or ()))
                rows = await cur.fetchall()
                return list(rows)

    async def create_schema(self) -> None:
        await self._create_core_tables()
        await self._migrate_existing_tables()
        await self._create_daily_deliveries_table()

    async def _create_core_tables(self) -> None:
        if not await self._table_exists("users"):
            await self.execute(
                """
                CREATE TABLE users (
                    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                    tg_id BIGINT NOT NULL UNIQUE,
                    is_sub TINYINT NOT NULL DEFAULT 0,
                    language ENUM('ru', 'en') NOT NULL DEFAULT 'ru',
                    current_quiz_card_id INT NULL,
                    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
                    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
                    INDEX idx_users_is_sub (is_sub)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )

        if not await self._table_exists("cards"):
            await self.execute(
                """
                CREATE TABLE cards (
                    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                    topic VARCHAR(255) NOT NULL,
                    subtopic VARCHAR(255) NOT NULL,
                    question_ru TEXT NOT NULL,
                    answer_ru MEDIUMTEXT NOT NULL,
                    explanation_ru MEDIUMTEXT NOT NULL,
                    question_en TEXT NOT NULL,
                    answer_en MEDIUMTEXT NOT NULL,
                    explanation_en MEDIUMTEXT NOT NULL,
                    source_file VARCHAR(1024) NOT NULL,
                    source_anchor VARCHAR(512) NOT NULL,
                    source_text MEDIUMTEXT NOT NULL,
                    source_key CHAR(64) NULL,
                    source_hash CHAR(64) NOT NULL,
                    is_active TINYINT NOT NULL DEFAULT 1,
                    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
                    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
                    UNIQUE KEY uq_cards_source_key (source_key),
                    INDEX idx_cards_active (is_active),
                    INDEX idx_cards_topic (topic)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )

        if not await self._table_exists("quiz_attempts"):
            user_id_type = await self._column_type("users", "id", "INT")
            card_id_type = await self._column_type("cards", "id", "INT")
            await self.execute(
                f"""
                CREATE TABLE quiz_attempts (
                    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                    user_id {user_id_type} NOT NULL,
                    card_id {card_id_type} NOT NULL,
                    user_answer MEDIUMTEXT NOT NULL,
                    score INT NOT NULL,
                    feedback TEXT NOT NULL,
                    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
                    INDEX idx_quiz_attempts_user_created (user_id, created_at),
                    CONSTRAINT fk_quiz_attempts_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                    CONSTRAINT fk_quiz_attempts_card FOREIGN KEY (card_id) REFERENCES cards(id) ON DELETE CASCADE
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )

    async def _migrate_existing_tables(self) -> None:
        card_id_type = await self._column_type("cards", "id", "INT")

        await self._modify_column_if_exists("users", "is_sub", "TINYINT NOT NULL DEFAULT 0")
        await self._modify_column_if_exists("users", "language", "ENUM('en', 'ru') NOT NULL DEFAULT 'ru'")
        await self._add_column_if_missing("users", "current_quiz_card_id", f"{card_id_type} NULL")
        await self._add_index_if_missing("users", "uq_users_tg_id", "UNIQUE KEY uq_users_tg_id (tg_id)")
        await self._add_index_if_missing("users", "idx_users_is_sub", "INDEX idx_users_is_sub (is_sub)")

        await self._add_column_if_missing("cards", "source_anchor", "VARCHAR(512) NULL")
        await self._add_column_if_missing("cards", "source_key", "CHAR(64) NULL")
        await self._add_column_if_missing("cards", "source_hash", "CHAR(64) NULL")
        await self._add_column_if_missing("cards", "is_active", "TINYINT NOT NULL DEFAULT 1")
        await self._add_column_if_missing(
            "cards",
            "updated_at",
            "DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)",
        )
        await self._add_index_if_missing("cards", "uq_cards_source_key", "UNIQUE KEY uq_cards_source_key (source_key)")
        await self._add_index_if_missing("cards", "idx_cards_active", "INDEX idx_cards_active (is_active)")

    async def _create_daily_deliveries_table(self) -> None:
        if await self._table_exists("daily_deliveries"):
            return

        user_id_type = await self._column_type("users", "id", "INT")
        card_id_type = await self._column_type("cards", "id", "INT")
        await self.execute(
            f"""
            CREATE TABLE daily_deliveries (
                id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                user_id {user_id_type} NOT NULL,
                card_id {card_id_type} NOT NULL,
                sent_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
                UNIQUE KEY uq_daily_deliveries_user_card (user_id, card_id),
                INDEX idx_daily_deliveries_sent_at (sent_at),
                CONSTRAINT fk_daily_deliveries_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                CONSTRAINT fk_daily_deliveries_card FOREIGN KEY (card_id) REFERENCES cards(id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )

    async def _table_exists(self, table_name: str) -> bool:
        row = await self.fetchone(
            """
            SELECT 1
            FROM information_schema.TABLES
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
            LIMIT 1
            """,
            (self._settings.mysql_database, table_name),
        )
        return row is not None

    async def _column_exists(self, table_name: str, column_name: str) -> bool:
        row = await self.fetchone(
            """
            SELECT 1
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = %s
            LIMIT 1
            """,
            (self._settings.mysql_database, table_name, column_name),
        )
        return row is not None

    async def _column_type(self, table_name: str, column_name: str, default: str) -> str:
        row = await self.fetchone(
            """
            SELECT COLUMN_TYPE
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = %s
            LIMIT 1
            """,
            (self._settings.mysql_database, table_name, column_name),
        )
        return str(row["COLUMN_TYPE"]).upper() if row else default

    async def _index_exists(self, table_name: str, index_name: str) -> bool:
        row = await self.fetchone(
            """
            SELECT 1
            FROM information_schema.STATISTICS
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND INDEX_NAME = %s
            LIMIT 1
            """,
            (self._settings.mysql_database, table_name, index_name),
        )
        return row is not None

    async def _add_column_if_missing(self, table_name: str, column_name: str, definition: str) -> None:
        if await self._column_exists(table_name, column_name):
            return
        await self.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")

    async def _modify_column_if_exists(self, table_name: str, column_name: str, definition: str) -> None:
        if not await self._column_exists(table_name, column_name):
            return
        await self.execute(f"ALTER TABLE {table_name} MODIFY COLUMN {column_name} {definition}")

    async def _add_index_if_missing(self, table_name: str, index_name: str, definition: str) -> None:
        if await self._index_exists(table_name, index_name):
            return
        await self.execute(f"ALTER TABLE {table_name} ADD {definition}")
