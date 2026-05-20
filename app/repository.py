from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.config import Settings
from app.db import Database


@dataclass(frozen=True)
class User:
    id: int
    tg_id: int
    is_sub: bool
    language: str
    current_quiz_card_id: int | None


@dataclass(frozen=True)
class Card:
    id: int
    topic: str
    subtopic: str
    question: str
    answer: str
    explanation: str
    source_file: str


STOPWORDS = {
    "что",
    "это",
    "как",
    "для",
    "или",
    "при",
    "над",
    "под",
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
    "are",
    "you",
}


class Repository:
    def __init__(self, db: Database, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    async def ensure_user(self, tg_id: int) -> User:
        await self._db.execute(
            """
            INSERT INTO users (tg_id, is_sub, language)
            VALUES (%s, %s, %s)
            ON DUPLICATE KEY UPDATE updated_at = CURRENT_TIMESTAMP(6)
            """,
            (tg_id, 0, self._settings.default_language),
        )
        user = await self.get_user(tg_id)
        if user is None:
            raise RuntimeError("Failed to create user")
        return user

    async def get_user(self, tg_id: int) -> User | None:
        row = await self._db.fetchone(
            "SELECT id, tg_id, is_sub, language, current_quiz_card_id FROM users WHERE tg_id = %s",
            (tg_id,),
        )
        return self._row_to_user(row) if row else None

    async def set_subscription(self, tg_id: int, is_sub: bool) -> User:
        await self.ensure_user(tg_id)
        await self._db.execute(
            "UPDATE users SET is_sub = %s, updated_at = CURRENT_TIMESTAMP(6) WHERE tg_id = %s",
            (1 if is_sub else 0, tg_id),
        )
        user = await self.get_user(tg_id)
        if user is None:
            raise RuntimeError("Failed to update user")
        return user

    async def set_language(self, tg_id: int, language: str) -> User:
        if language not in {"ru", "en"}:
            language = self._settings.default_language
        await self.ensure_user(tg_id)
        await self._db.execute(
            "UPDATE users SET language = %s, updated_at = CURRENT_TIMESTAMP(6) WHERE tg_id = %s",
            (language, tg_id),
        )
        user = await self.get_user(tg_id)
        if user is None:
            raise RuntimeError("Failed to update user")
        return user

    async def set_current_quiz(self, user_id: int, card_id: int | None) -> None:
        await self._db.execute(
            "UPDATE users SET current_quiz_card_id = %s, updated_at = CURRENT_TIMESTAMP(6) WHERE id = %s",
            (card_id, user_id),
        )

    async def get_subscribed_users(self) -> list[User]:
        rows = await self._db.fetchall(
            "SELECT id, tg_id, is_sub, language, current_quiz_card_id FROM users WHERE is_sub = 1"
        )
        return [self._row_to_user(row) for row in rows]

    async def get_random_card(self, language: str, user_id: int | None = None, prefer_new: bool = False) -> Card | None:
        suffix = "en" if language == "en" else "ru"
        params: tuple[Any, ...] = ()
        if user_id is not None and prefer_new:
            row = await self._db.fetchone(
                f"""
                SELECT c.id, c.topic, c.subtopic, c.question_{suffix} AS question,
                       c.answer_{suffix} AS answer, c.explanation_{suffix} AS explanation,
                       c.source_file
                FROM cards c
                LEFT JOIN daily_deliveries d ON d.card_id = c.id AND d.user_id = %s
                WHERE c.is_active = 1 AND d.id IS NULL
                ORDER BY RAND()
                LIMIT 1
                """,
                (user_id,),
            )
            if row:
                return self._row_to_card(row)

        row = await self._db.fetchone(
            f"""
            SELECT id, topic, subtopic, question_{suffix} AS question,
                   answer_{suffix} AS answer, explanation_{suffix} AS explanation,
                   source_file
            FROM cards
            WHERE is_active = 1
            ORDER BY RAND()
            LIMIT 1
            """,
            params,
        )
        return self._row_to_card(row) if row else None

    async def get_card(self, card_id: int, language: str) -> Card | None:
        suffix = "en" if language == "en" else "ru"
        row = await self._db.fetchone(
            f"""
            SELECT id, topic, subtopic, question_{suffix} AS question,
                   answer_{suffix} AS answer, explanation_{suffix} AS explanation,
                   source_file
            FROM cards
            WHERE id = %s AND is_active = 1
            """,
            (card_id,),
        )
        return self._row_to_card(row) if row else None

    async def mark_delivered(self, user_id: int, card_id: int) -> None:
        await self._db.execute(
            "INSERT IGNORE INTO daily_deliveries (user_id, card_id) VALUES (%s, %s)",
            (user_id, card_id),
        )

    async def save_quiz_attempt(self, user_id: int, card_id: int, user_answer: str, score: int, feedback: str) -> None:
        await self._db.execute(
            """
            INSERT INTO quiz_attempts (user_id, card_id, user_answer, score, feedback)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (user_id, card_id, user_answer, score, feedback),
        )

    async def stats_for_user(self, user_id: int) -> dict[str, int | float]:
        row = await self._db.fetchone(
            """
            SELECT COUNT(*) AS total, COALESCE(AVG(score), 0) AS avg_score
            FROM quiz_attempts
            WHERE user_id = %s
            """,
            (user_id,),
        )
        return {
            "total": int(row["total"] if row else 0),
            "avg_score": float(row["avg_score"] if row else 0),
        }

    async def cards_count(self) -> int:
        row = await self._db.fetchone("SELECT COUNT(*) AS total FROM cards WHERE is_active = 1")
        return int(row["total"] if row else 0)

    def evaluate_answer(self, user_answer: str, expected_answer: str, language: str) -> tuple[int, str]:
        user_tokens = self._keywords(user_answer)
        expected_tokens = self._keywords(expected_answer)

        if not user_tokens or not expected_tokens:
            score = 0
        else:
            matched = user_tokens & expected_tokens
            score = round(min(100, (len(matched) / max(4, len(expected_tokens))) * 140))

        if language == "en":
            if score >= 70:
                feedback = "Looks good. You caught the main idea."
            elif score >= 40:
                feedback = "Partly right. Compare your answer with the reference."
            else:
                feedback = "Not close enough yet. Read the reference answer and try another card."
        else:
            if score >= 70:
                feedback = "Похоже, хорошо. Главную мысль ты поймал."
            elif score >= 40:
                feedback = "Частично верно. Сверься с эталонным ответом."
            else:
                feedback = "Пока слабое совпадение. Прочитай эталон и попробуй еще карточку."

        return score, feedback

    @staticmethod
    def _keywords(text: str) -> set[str]:
        tokens = re.findall(r"[a-zа-яё0-9_]{3,}", text.lower())
        return {token for token in tokens if token not in STOPWORDS}

    @staticmethod
    def _row_to_user(row: dict[str, Any]) -> User:
        return User(
            id=int(row["id"]),
            tg_id=int(row["tg_id"]),
            is_sub=bool(row["is_sub"]),
            language=str(row["language"]),
            current_quiz_card_id=int(row["current_quiz_card_id"]) if row["current_quiz_card_id"] else None,
        )

    @staticmethod
    def _row_to_card(row: dict[str, Any]) -> Card:
        return Card(
            id=int(row["id"]),
            topic=str(row["topic"]),
            subtopic=str(row["subtopic"]),
            question=str(row["question"]),
            answer=str(row["answer"]),
            explanation=str(row["explanation"]),
            source_file=str(row["source_file"]),
        )
