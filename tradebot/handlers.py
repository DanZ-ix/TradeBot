import asyncio
import logging
from pathlib import Path
from typing import Dict

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, FSInputFile, Message, ReplyKeyboardRemove

from .database import Database
from .gift import GIFT_CALLBACK, REVIEW_CALLBACK, receive_gift_callback, show_gift_menu
from .keyboards import (
    RESTART_TEST, RESUME_TEST, START_TEST, question_keyboard, start_keyboard,
)
from .quiz import LEVELS, QUESTIONS, WELCOME, level_for_score, product_for_session

PRODUCT_IMAGES_DIR = Path(__file__).resolve().parents[1] / "data" / "images"


async def send_question(message: Message, index: int):
    await message.answer(
        "<b>Вопрос {} из 8</b>\n\n{}".format(index + 1, QUESTIONS[index]["text"]),
        reply_markup=question_keyboard(index),
    )


async def send_final_result(message: Message, db: Database, telegram_id: int, session: Dict):
    score = int(session["score"])
    level_code, level = level_for_score(score)
    product_code = product_for_session(session)

    saved = await db.complete_session(
        telegram_id, int(session["id"]), level_code, product_code
    )
    if saved is None:
        await message.answer(
            "Этот результат уже сохранён. Отправь /history для просмотра."
        )
        return

    text = f"<b>{level['heading']}</b>\n\n{level['description']}"
    progress_message = await message.answer(
        "⏳ Считаю результат…", reply_markup=ReplyKeyboardRemove()
    )
    await asyncio.sleep(3)
    await progress_message.delete()
    await message.answer(text)
    await asyncio.sleep(10)
    await message.answer_photo(
        FSInputFile(PRODUCT_IMAGES_DIR / f"{product_code}.jpg"),
        caption="На основе твоих ответов, вот такой формат сотрудничества я тебе предлагаю👆",
    )


def build_router(db: Database) -> Router:
    router = Router()

    async def show_quiz_menu(message: Message, user_id: int):
        active = await db.get_active_session(user_id)
        if active:
            idx = int(active["current_question"])
            if idx < len(QUESTIONS):
                await message.answer(
                    WELCOME + "\n\nУ тебя есть незавершённый тест. "
                    "Можно продолжить его или начать заново.",
                    reply_markup=start_keyboard(True),
                )
                return
        await message.answer(WELCOME, reply_markup=start_keyboard(False))

    @router.message(CommandStart(deep_link=True, magic=F.args == "start_test"))
    async def cmd_start(message: Message):
        await db.register_user(message.from_user)
        await show_quiz_menu(message, message.from_user.id)

    @router.callback_query(F.data == REVIEW_CALLBACK)
    async def open_review_quiz(callback: CallbackQuery):
        await callback.answer()
        if isinstance(callback.message, Message):
            await db.register_user(callback.from_user)
            await show_quiz_menu(callback.message, callback.from_user.id)

    @router.message(CommandStart())
    async def cmd_gift_start(message: Message):
        await db.register_user(message.from_user)
        await show_gift_menu(message)

    router.callback_query.register(receive_gift_callback, F.data == GIFT_CALLBACK)

    @router.message(Command("cancel"))
    async def cmd_cancel(message: Message):
        await db.cancel_active_session(message.from_user.id)
        await message.answer(
            "Тест остановлен. Прогресс сохранён в истории как отменённый. "
            "Чтобы начать заново, отправь /start.",
            reply_markup=ReplyKeyboardRemove(),
        )

    @router.message(Command("history"))
    async def cmd_history(message: Message):
        rows = await db.get_result_history(message.from_user.id)
        if not rows:
            await message.answer("Пока нет завершённых прохождений теста.")
            return
        lines = ["<b>Последние результаты:</b>"]
        for i, row in enumerate(rows, 1):
            level = LEVELS.get(row["trader_level"], {}).get("title", row["trader_level"])
            lines.append(
                "{}. {} — {} баллов\n   Продукт: <code>{}</code>\n   {}".format(
                    i, level, row["score"], row["product_code"], row["created_at"]
                )
            )
        await message.answer("\n\n".join(lines))

    @router.message(F.text.in_({START_TEST, RESTART_TEST}))
    async def start_test(message: Message):
        await db.register_user(message.from_user)
        await db.start_session(message.from_user.id)
        await send_question(message, 0)

    @router.message(F.text == RESUME_TEST)
    async def resume_test(message: Message):
        active = await db.get_active_session(message.from_user.id)
        if not active or int(active["current_question"]) >= len(QUESTIONS):
            await message.answer("Активный тест не найден.", reply_markup=start_keyboard(False))
            return
        await message.answer("Продолжаем с того места, где остановились.")
        await send_question(message, int(active["current_question"]))

    @router.message(F.text.in_({answer for question in QUESTIONS for answer in question["answers"]}))
    async def receive_answer(message: Message):
        active = await db.get_active_session(message.from_user.id)
        if not active:
            await message.answer("Активный тест не найден.", reply_markup=start_keyboard(False))
            return

        q_index = int(active["current_question"])
        if q_index >= len(QUESTIONS) or message.text not in QUESTIONS[q_index]["answers"]:
            await message.answer("Используй кнопки текущего вопроса.")
            return
        a_index = QUESTIONS[q_index]["answers"].index(message.text)

        accepted, updated = await db.record_answer(
            message.from_user.id, int(active["id"]), q_index, a_index
        )
        if not accepted:
            await message.answer(
                "Ответ уже обработан или тест завершён. Если бот не показал следующий "
                "вопрос, отправь /start и выбери продолжение теста."
            )
            return

        next_index = int(updated["current_question"])
        if next_index < len(QUESTIONS):
            await send_question(message, next_index)
        else:
            try:
                await send_final_result(
                    message, db, message.from_user.id, updated
                )
            except Exception:
                logging.exception("Ошибка при формировании результата")
                await message.answer(
                    "Не удалось сформировать результат. Данные ответов сохранены. "
                    "Напиши администратору бота."
                )

    return router
