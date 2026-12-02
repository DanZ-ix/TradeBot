import asyncio
from pathlib import Path

from aiogram.types import (
    CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup,
    Message, ReplyKeyboardRemove,
)

GIFT_BUTTON = "🎁 Получить подарок"
GIFT_CALLBACK = "gift:download"
REVIEW_CALLBACK = "quiz:review"
GIFT_PDF = Path(__file__).resolve().parents[1] / "data" / "gift.pdf"

WELCOME = (
    "Привет! Рад видеть тебя здесь! Это бот канала «Зеленый Трейдер», "
    "в котором собраны полезные материалы и приятные бонусы для тех, кто "
    "интересуется трейдингом. Выбирай, забирай и пользуйся! 😉"
)

CAPTION = (
    "🎁 Как и обещал, отправляю практикум «ДО СДЕЛКИ — 7 проверок, которые могут спасти твой депозит».\n\n"
    "Внутри ты найдёшь 7 проверок перед входом в сделку:\n"
    "— как оценить причину входа;\n"
    "— как определить риск и размер позиции;\n"
    "— как проверить соотношение прибыли и риска;\n"
    "— как учитывать открытые позиции;\n"
    "— как не поддаваться эмоциям после входа.\n\n"
    "📌 Начни с последних 10 закрытых сделок, чтобы увидеть, где чаще всего нарушается твой торговый план.\n\n"
    "А последнюю страницу сохрани - там находится карточка сделки, которую можно заполнять перед каждым входом.\n\n"
    "Скачивай, изучай и применяй на практике! 📈"
)

REVIEW_TEXT = (
    "Сомневаешься в своих открытых сделках? Не понимаешь, правильно ли оценил ситуацию и что делать дальше? "
    "Я могу помочь разобраться. Посмотрю на твою сделку, проанализирую ситуацию и объясню, "
    "на что стоит обратить внимание. Нажми на кнопку «Хочу разбор» 👇"
)


async def show_gift_menu(message: Message):
    await message.answer(
        WELCOME,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=GIFT_BUTTON, callback_data=GIFT_CALLBACK)
        ]]),
    )


async def receive_gift_callback(callback: CallbackQuery):
    await callback.answer()
    if isinstance(callback.message, Message):
        await send_gift(callback.message)


async def send_gift(message: Message):
    if not GIFT_PDF.is_file():
        await message.answer("Практикум пока недоступен. Попробуй чуть позже.")
        return

    await message.answer_document(
        FSInputFile(GIFT_PDF), caption=CAPTION, reply_markup=ReplyKeyboardRemove()
    )
    await asyncio.sleep(10 * 60)
    await message.answer(
        REVIEW_TEXT,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Хочу разбор", callback_data=REVIEW_CALLBACK)
        ]]),
    )
