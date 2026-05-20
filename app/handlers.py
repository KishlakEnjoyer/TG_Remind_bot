from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.messages import fact_text, quiz_question_text, quiz_result_text, welcome_text
from app.repository import Repository


def create_router(repository: Repository) -> Router:
    router = Router()

    @router.message(Command("start"))
    async def start(message: Message) -> None:
        if message.from_user is None:
            return
        user = await repository.ensure_user(message.from_user.id)
        cards_count = await repository.cards_count()
        await message.answer(welcome_text(user, cards_count))

    @router.message(Command("subscribe"))
    async def subscribe(message: Message) -> None:
        if message.from_user is None:
            return
        user = await repository.set_subscription(message.from_user.id, True)
        text = "Subscribed. I will send you one card every day." if user.language == "en" else "Подписал. Буду присылать одну карточку каждый день."
        await message.answer(text)

    @router.message(Command("unsubscribe"))
    async def unsubscribe(message: Message) -> None:
        if message.from_user is None:
            return
        user = await repository.set_subscription(message.from_user.id, False)
        text = "Unsubscribed. /subscribe turns it back on." if user.language == "en" else "Отписал. /subscribe снова включит рассылку."
        await message.answer(text)

    @router.message(Command("language"))
    async def language(message: Message) -> None:
        if message.from_user is None:
            return
        user = await repository.ensure_user(message.from_user.id)
        text = "Choose language:" if user.language == "en" else "Выбери язык рассылки:"
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="Русский", callback_data="language:ru"),
                    InlineKeyboardButton(text="English", callback_data="language:en"),
                ]
            ]
        )
        await message.answer(text, reply_markup=keyboard)

    @router.callback_query(lambda call: call.data in {"language:ru", "language:en"})
    async def language_callback(callback: CallbackQuery) -> None:
        if callback.from_user is None or callback.data is None:
            return
        language_code = callback.data.split(":", 1)[1]
        user = await repository.set_language(callback.from_user.id, language_code)
        text = "Language switched to English." if user.language == "en" else "Язык переключен на русский."
        await callback.answer()
        if callback.message:
            await callback.message.answer(text)

    @router.message(Command("fact"))
    async def fact(message: Message) -> None:
        if message.from_user is None:
            return
        user = await repository.ensure_user(message.from_user.id)
        card = await repository.get_random_card(user.language, user.id, prefer_new=True)
        if card is None:
            text = "No active cards yet." if user.language == "en" else "Пока нет активных карточек."
            await message.answer(text)
            return
        await repository.mark_delivered(user.id, card.id)
        await message.answer(fact_text(card, user.language))

    @router.message(Command("quiz"))
    async def quiz(message: Message) -> None:
        if message.from_user is None:
            return
        user = await repository.ensure_user(message.from_user.id)
        card = await repository.get_random_card(user.language)
        if card is None:
            text = "No active cards yet." if user.language == "en" else "Пока нет активных карточек."
            await message.answer(text)
            return
        await repository.set_current_quiz(user.id, card.id)
        await message.answer(quiz_question_text(card, user.language))

    @router.message(Command("stats"))
    async def stats(message: Message) -> None:
        if message.from_user is None:
            return
        user = await repository.ensure_user(message.from_user.id)
        stats_data = await repository.stats_for_user(user.id)
        if user.language == "en":
            text = f"Quiz attempts: {stats_data['total']}\nAverage score: {stats_data['avg_score']:.1f}/100"
        else:
            text = f"Попыток квиза: {stats_data['total']}\nСредняя оценка: {stats_data['avg_score']:.1f}/100"
        await message.answer(text)

    @router.message()
    async def quiz_answer(message: Message) -> None:
        if message.from_user is None or not message.text:
            return
        if message.text.startswith("/"):
            return

        user = await repository.ensure_user(message.from_user.id)
        if user.current_quiz_card_id is None:
            return

        card = await repository.get_card(user.current_quiz_card_id, user.language)
        await repository.set_current_quiz(user.id, None)
        if card is None:
            text = "This quiz card is no longer active." if user.language == "en" else "Эта карточка квиза уже неактивна."
            await message.answer(text)
            return

        score, feedback = repository.evaluate_answer(message.text, card.answer, user.language)
        await repository.save_quiz_attempt(user.id, card.id, message.text, score, feedback)
        await message.answer(quiz_result_text(score, feedback, card, user.language))

    return router
