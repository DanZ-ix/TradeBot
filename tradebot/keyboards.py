from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

from .quiz import QUESTIONS

START_TEST = "Пройти тест"
RESTART_TEST = "Начать заново"
RESUME_TEST = "Продолжить тест"


def question_keyboard(index: int) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=answer)] for answer in QUESTIONS[index]["answers"]],
        resize_keyboard=True,
    )


def start_keyboard(has_active: bool) -> ReplyKeyboardMarkup:
    labels = (RESUME_TEST, RESTART_TEST) if has_active else (START_TEST,)
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=label)] for label in labels],
        resize_keyboard=True,
    )
