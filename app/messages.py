from __future__ import annotations

from app.repository import Card, User

MAX_TELEGRAM_TEXT = 3900


def trim_for_telegram(text: str, limit: int = MAX_TELEGRAM_TEXT) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return f"{text[: limit - 20].rstrip()}\n\n...[cut]"


def welcome_text(user: User, cards_count: int) -> str:
    if user.language == "en":
        return (
            "I am ready. Use /subscribe to receive a daily knowledge card, "
            "/fact for a random card, /quiz for practice, and /language to switch language.\n\n"
            f"Active cards: {cards_count}"
        )
    return (
        "Я готов. Жми /subscribe, чтобы получать ежедневную карточку, "
        "/fact для случайного факта, /quiz для проверки знаний и /language для смены языка.\n\n"
        f"Активных карточек: {cards_count}"
    )


def fact_text(card: Card, language: str) -> str:
    if language == "en":
        text = (
            f"Daily card\n\n"
            f"Topic: {card.topic}\n"
            f"Section: {card.subtopic}\n\n"
            f"{card.answer}\n\n"
            f"{card.explanation}"
        )
    else:
        text = (
            f"Карточка дня\n\n"
            f"Тема: {card.topic}\n"
            f"Раздел: {card.subtopic}\n\n"
            f"{card.answer}\n\n"
            f"{card.explanation}"
        )
    return trim_for_telegram(text)


def quiz_question_text(card: Card, language: str) -> str:
    if language == "en":
        return trim_for_telegram(f"Question:\n\n{card.question}\n\nReply with your answer in one message.")
    return trim_for_telegram(f"Вопрос:\n\n{card.question}\n\nОтветь одним сообщением.")


def quiz_result_text(score: int, feedback: str, card: Card, language: str) -> str:
    if language == "en":
        text = (
            f"Score: {score}/100\n"
            f"{feedback}\n\n"
            f"Reference answer:\n{card.answer}\n\n"
            f"{card.explanation}"
        )
    else:
        text = (
            f"Оценка: {score}/100\n"
            f"{feedback}\n\n"
            f"Эталонный ответ:\n{card.answer}\n\n"
            f"{card.explanation}"
        )
    return trim_for_telegram(text)
